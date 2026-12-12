import axios, {
	type AxiosInstance,
	type AxiosRequestConfig,
	type AxiosResponse,
	type AxiosError,
	type InternalAxiosRequestConfig,
} from "axios";
import { logger } from "@/shared/services/logger.service";
import { CSRF_TOKEN_ENDPOINT } from "@/shared/constants";
import { API_CONFIG } from "./config";
import type { DjangoErrorResponse } from "@/shared/types/api.types";
import {
	isDjangoDetailError,
	isDjangoNonFieldErrors,
	isDjangoFieldErrors,
} from "@/shared/types/api.types";

export interface ApiError {
	message: string;
	status: number;
	fieldErrors?: Record<string, string[]>;
}

/** Request config carrying the client's own bookkeeping flags. */
type ManagedRequestConfig = InternalAxiosRequestConfig & {
	/** Set on the single replay after a CSRF failure so it can never loop. */
	_csrfRetried?: boolean;
	/** Set on the token fetch so its failure never triggers a logout. */
	_csrfTokenFetch?: boolean;
};

const SAFE_METHODS = ["GET", "HEAD", "OPTIONS"];
const CSRF_FAILURE_PREFIX = "CSRF Failed";
const SESSION_EXPIRED_DETAIL = "Authentication credentials were not provided.";

const isCsrfTokenResponse = (value: unknown): value is { csrfToken: string } =>
	typeof value === "object" &&
	value !== null &&
	"csrfToken" in value &&
	typeof value.csrfToken === "string" &&
	value.csrfToken.length > 0;

const getDetail = (data: unknown): string | null =>
	typeof data === "object" &&
	data !== null &&
	"detail" in data &&
	typeof data.detail === "string"
		? data.detail
		: null;

export class ApiClientService {
	private client: AxiosInstance;
	private onUnauthorised: (() => void) | null = null;
	/**
	 * CSRF token held in memory only. The CSRF cookie is host-only, so a page
	 * on the profiles host cannot read it; the token comes from the API instead.
	 */
	private csrfToken: string | null = null;
	private csrfTokenRequest: Promise<string> | null = null;

	constructor() {
		this.client = axios.create({
			baseURL: API_CONFIG.BASE_URL,
			timeout: API_CONFIG.TIMEOUT,
			headers: { "Content-Type": "application/json" },
			withCredentials: true,
		});

		this.setupInterceptors();
	}

	/**
	 * Fetches the current CSRF token from the API. Concurrent callers share one
	 * request unless a refresh is forced (for example after a session change).
	 */
	private fetchCsrfToken(force: boolean): Promise<string> {
		if (!force) {
			if (this.csrfToken) return Promise.resolve(this.csrfToken);
			if (this.csrfTokenRequest) return this.csrfTokenRequest;
		}
		const config: AxiosRequestConfig & { _csrfTokenFetch: boolean } = {
			_csrfTokenFetch: true,
		};
		const request: Promise<string> = this.client
			.get<unknown>(CSRF_TOKEN_ENDPOINT, config)
			.then((response) => {
				if (!isCsrfTokenResponse(response.data)) {
					throw new Error("CSRF token response was malformed");
				}
				this.csrfToken = response.data.csrfToken;
				return response.data.csrfToken;
			})
			.finally(() => {
				if (this.csrfTokenRequest === request) {
					this.csrfTokenRequest = null;
				}
			});
		this.csrfTokenRequest = request;
		return request;
	}

	/** Fetches a fresh CSRF token, replacing any held one. */
	async refreshCsrfToken(): Promise<string> {
		return this.fetchCsrfToken(true);
	}

	/** Discards the held CSRF token so the next write fetches a new one. */
	clearCsrfToken(): void {
		this.csrfToken = null;
	}

	private setupInterceptors(): void {
		// Request interceptor to add the CSRF token to unsafe methods
		this.client.interceptors.request.use(
			async (config) => {
				const method = (config.method ?? "get").toUpperCase();
				if (!SAFE_METHODS.includes(method)) {
					config.headers["X-CSRFToken"] = await this.fetchCsrfToken(false);
				}
				return config;
			},
			(error) => {
				return Promise.reject(error);
			}
		);

		// Response interceptor for error handling
		this.client.interceptors.response.use(
			(response: AxiosResponse) => response,
			async (error: AxiosError) => {
				if (error.response) {
					const status = error.response.status;
					const config = error.config as ManagedRequestConfig | undefined;
					switch (status) {
						case 401:
							if (config?._csrfTokenFetch) break;
							logger.warn("Unauthorised access (401) - triggering logout");
							await this.handleUnauthorised();
							break;
						case 403: {
							logger.error("Access forbidden (403)", {
								data: error.response.data,
							});
							if (config?._csrfTokenFetch) break;
							const detail = getDetail(error.response.data);
							if (detail?.startsWith(CSRF_FAILURE_PREFIX)) {
								// The held token is stale (for example after a session
								// change). Replay the request once with a fresh token.
								if (!config || config._csrfRetried) break;
								config._csrfRetried = true;
								try {
									await this.fetchCsrfToken(true);
								} catch {
									logger.warn("CSRF token refresh failed");
									break;
								}
								return this.client.request(config);
							}
							// Only an unauthenticated 403 means the session expired. A
							// permission-denied 403 must not log the user out.
							if (detail === SESSION_EXPIRED_DETAIL) {
								logger.warn("Unauthenticated 403 - session expired");
								await this.handleUnauthorised();
							}
							break;
						}
						case 404:
							logger.error("Resource not found", {
								data: error.response.data,
							});
							break;
						case 500:
							logger.error("Server error", {
								data: error.response.data,
							});
							break;
						default:
							logger.error(`Error ${status}`, {
								data: error.response.data,
							});
					}
				} else if (error.request) {
					// Network error - server unreachable. Do NOT trigger logout.
					logger.error("No response from server (network error)");
				} else {
					logger.error("Request error", { message: error.message });
				}
				throw this.createApiError(error);
			}
		);
	}

	private async handleUnauthorised(): Promise<void> {
		// The held token belongs to the ended session. The session cookie is
		// HttpOnly and is expired by the backend on logout.
		this.csrfToken = null;

		// Dispatch event that authStore listens to
		window.dispatchEvent(new CustomEvent("auth:unauthorised"));

		// Trigger the unauthorised handler if set
		if (this.onUnauthorised) {
			this.onUnauthorised();
		}
	}

	private createApiError(error: AxiosError): ApiError {
		const status = error.response?.status || 0;
		const data = error.response?.data as DjangoErrorResponse | undefined;

		let message = "An error occurred";
		let fieldErrors: Record<string, string[]> | undefined;

		// For 500 errors, always use a generic message (response is often HTML)
		if (status >= 500) {
			return {
				message: "A server error occurred. Please try again later.",
				status,
			};
		}

		if (data) {
			if (isDjangoDetailError(data)) {
				message = data.detail;
			} else if (isDjangoNonFieldErrors(data)) {
				message = data.non_field_errors[0] ?? message;
			} else if (isDjangoFieldErrors(data)) {
				fieldErrors = {};
				const fieldMessages: string[] = [];

				// Check for common single-message error keys first
				if ("error" in data && typeof data.error === "string") {
					message = data.error;
				} else {
					Object.entries(data).forEach(([field, errors]) => {
						if (errors) {
							const errorArray = Array.isArray(errors) ? errors : [errors];
							fieldErrors![field] = errorArray;
							fieldMessages.push(`${field}: ${errorArray[0]}`);
						}
					});

					if (fieldMessages.length > 0) {
						message = fieldMessages[0];
					}
				}
			} else if (typeof data === "string") {
				// Only use string data if it's short (not HTML)
				if (data.length < 200 && !data.includes("<!DOCTYPE")) {
					message = data;
				}
			}
		}

		return {
			message,
			status,
			fieldErrors,
		};
	}

	// Basic HTTP methods
	async get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
		const response = await this.client.get<T>(url, config);
		return response.data;
	}

	async post<T>(
		url: string,
		data?: unknown,
		config?: AxiosRequestConfig
	): Promise<T> {
		const response = await this.client.post<T>(url, data, config);
		return response.data;
	}

	async put<T>(
		url: string,
		data?: unknown,
		config?: AxiosRequestConfig
	): Promise<T> {
		const response = await this.client.put<T>(url, data, config);
		return response.data;
	}

	async patch<T>(
		url: string,
		data?: unknown,
		config?: AxiosRequestConfig
	): Promise<T> {
		const response = await this.client.patch<T>(url, data, config);
		return response.data;
	}

	async delete<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
		const response = await this.client.delete<T>(url, config);
		return response.data;
	}

	// Blob methods for file downloads
	async getBlob(url: string, config?: AxiosRequestConfig): Promise<Blob> {
		const response = await this.client.get(url, {
			...config,
			responseType: "blob",
		});
		return response.data;
	}

	async postBlob(
		url: string,
		data?: unknown,
		config?: AxiosRequestConfig
	): Promise<Blob> {
		const response = await this.client.post(url, data, {
			...config,
			responseType: "blob",
		});
		return response.data;
	}

	// Configuration methods
	setUnauthorisedHandler(handler: () => void): void {
		this.onUnauthorised = handler;
	}

	// Get the raw axios instance if needed for special cases
	getRawClient(): AxiosInstance {
		return this.client;
	}
}

export const apiClient = new ApiClientService();
