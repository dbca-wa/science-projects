import { describe, it, expect, beforeEach, vi } from "vitest";
import { ApiClientService } from "./client.service";

/**
 * API Client tests.
 *
 * These exercise the real ApiClientService by mocking axios so the actual
 * request/response interceptors and error-mapping logic run. The axios
 * instance is replaced with a stub whose interceptor registrations are
 * captured, letting us invoke the interceptor handlers directly.
 */

// Minimal shapes for the values the interceptors actually touch.
type RequestConfigLike = {
	method?: string;
	headers: Record<string, string>;
	_csrfRetried?: boolean;
	_csrfTokenFetch?: boolean;
};
type ResponseLike = { data: unknown; status?: number };
type AxiosErrorLike = {
	config?: RequestConfigLike;
	response?: { status: number; data?: unknown };
	request?: unknown;
	message?: string;
};

const { mockInstance, captured } = vi.hoisted(() => {
	const captured = {
		request: {
			fulfilled: undefined as unknown,
			rejected: undefined as unknown,
		},
		response: {
			fulfilled: undefined as unknown,
			rejected: undefined as unknown,
		},
	};
	const mockInstance = {
		interceptors: {
			request: {
				use: (fulfilled: unknown, rejected: unknown) => {
					captured.request.fulfilled = fulfilled;
					captured.request.rejected = rejected;
				},
			},
			response: {
				use: (fulfilled: unknown, rejected: unknown) => {
					captured.response.fulfilled = fulfilled;
					captured.response.rejected = rejected;
				},
			},
		},
		get: vi.fn(),
		post: vi.fn(),
		put: vi.fn(),
		patch: vi.fn(),
		delete: vi.fn(),
		request: vi.fn(),
	};
	return { mockInstance, captured };
});

vi.mock("axios", () => ({
	default: {
		create: () => mockInstance,
	},
}));
vi.mock("@/shared/services/logger.service");

const TOKEN_ENDPOINT = "users/log-in";
const CSRF_FAILURE = {
	detail:
		"CSRF Failed: CSRF token from the 'X-Csrftoken' HTTP header incorrect.",
};

// Typed accessors for the captured interceptor handlers.
const runRequest = (config: RequestConfigLike): Promise<RequestConfigLike> =>
	(
		captured.request.fulfilled as (
			c: RequestConfigLike
		) => Promise<RequestConfigLike>
	)(config);
const runRequestError = (error: unknown): Promise<unknown> =>
	(captured.request.rejected as (e: unknown) => Promise<unknown>)(error);
const runResponse = (response: ResponseLike): ResponseLike =>
	(captured.response.fulfilled as (r: ResponseLike) => ResponseLike)(response);
const runResponseError = (error: AxiosErrorLike): Promise<unknown> =>
	(captured.response.rejected as (e: AxiosErrorLike) => Promise<unknown>)(
		error
	);

const tokenResponse = (token: string) => ({ data: { csrfToken: token } });

describe("ApiClientService", () => {
	let client: ApiClientService;

	beforeEach(() => {
		vi.clearAllMocks();
		mockInstance.get.mockReset();
		mockInstance.request.mockReset();
		mockInstance.get.mockResolvedValue(tokenResponse("token-1"));
		// Reconstructing re-registers the interceptors against this instance.
		client = new ApiClientService();
	});

	describe("request interceptor - CSRF token", () => {
		it("fetches the token before the first unsafe request and attaches it", async () => {
			const config = await runRequest({ method: "post", headers: {} });

			expect(config.headers["X-CSRFToken"]).toBe("token-1");
			expect(mockInstance.get).toHaveBeenCalledTimes(1);
			expect(mockInstance.get).toHaveBeenCalledWith(
				TOKEN_ENDPOINT,
				expect.objectContaining({ _csrfTokenFetch: true })
			);
		});

		it("reuses the held token for later unsafe requests", async () => {
			await runRequest({ method: "post", headers: {} });
			const config = await runRequest({ method: "delete", headers: {} });

			expect(config.headers["X-CSRFToken"]).toBe("token-1");
			expect(mockInstance.get).toHaveBeenCalledTimes(1);
		});

		it.each(["get", "head", "options"])(
			"sends no token and fetches nothing for %s",
			async (method) => {
				const config = await runRequest({ method, headers: {} });

				expect(config.headers["X-CSRFToken"]).toBeUndefined();
				expect(mockInstance.get).not.toHaveBeenCalled();
			}
		);

		it("treats a missing method as a safe GET", async () => {
			const config = await runRequest({ headers: {} });

			expect(config.headers["X-CSRFToken"]).toBeUndefined();
			expect(mockInstance.get).not.toHaveBeenCalled();
		});

		it("shares one token fetch between concurrent unsafe requests", async () => {
			const [first, second] = await Promise.all([
				runRequest({ method: "post", headers: {} }),
				runRequest({ method: "put", headers: {} }),
			]);

			expect(first.headers["X-CSRFToken"]).toBe("token-1");
			expect(second.headers["X-CSRFToken"]).toBe("token-1");
			expect(mockInstance.get).toHaveBeenCalledTimes(1);
		});

		it("rejects the write when the token response is malformed", async () => {
			mockInstance.get.mockResolvedValue({ data: { ok: "CSRF cookie set" } });

			await expect(runRequest({ method: "post", headers: {} })).rejects.toThrow(
				"malformed"
			);
		});

		it("fetches a new token after clearCsrfToken", async () => {
			await runRequest({ method: "post", headers: {} });
			client.clearCsrfToken();
			mockInstance.get.mockResolvedValue(tokenResponse("token-2"));

			const config = await runRequest({ method: "post", headers: {} });

			expect(config.headers["X-CSRFToken"]).toBe("token-2");
			expect(mockInstance.get).toHaveBeenCalledTimes(2);
		});

		it("replaces the held token on refreshCsrfToken", async () => {
			await runRequest({ method: "post", headers: {} });
			mockInstance.get.mockResolvedValue(tokenResponse("token-2"));

			await expect(client.refreshCsrfToken()).resolves.toBe("token-2");
			const config = await runRequest({ method: "post", headers: {} });

			expect(config.headers["X-CSRFToken"]).toBe("token-2");
		});

		it("rejects with the original error from the request error handler", async () => {
			const error = new Error("request setup failed");

			await expect(runRequestError(error)).rejects.toBe(error);
		});
	});

	describe("response interceptor - success", () => {
		it("passes successful responses through unchanged", () => {
			const response = { data: { value: 1 }, status: 200 };

			expect(runResponse(response)).toBe(response);
		});
	});

	describe("response interceptor - CSRF failure", () => {
		it("refetches the token and replays the request once", async () => {
			await runRequest({ method: "post", headers: {} });
			mockInstance.get.mockResolvedValue(tokenResponse("token-2"));
			mockInstance.request.mockResolvedValue({ data: { saved: true } });
			const config: RequestConfigLike = { method: "post", headers: {} };

			const result = await runResponseError({
				config,
				response: { status: 403, data: CSRF_FAILURE },
			});

			expect(result).toEqual({ data: { saved: true } });
			expect(mockInstance.get).toHaveBeenCalledTimes(2);
			expect(mockInstance.request).toHaveBeenCalledTimes(1);
			expect(mockInstance.request).toHaveBeenCalledWith(config);
			expect(config._csrfRetried).toBe(true);
			// The replay passes back through the request interceptor
			const replayed = await runRequest(config);
			expect(replayed.headers["X-CSRFToken"]).toBe("token-2");
		});

		it("does not log the user out on a CSRF failure", async () => {
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);
			mockInstance.request.mockResolvedValue({ data: {} });

			await runResponseError({
				config: { method: "post", headers: {} },
				response: { status: 403, data: CSRF_FAILURE },
			});

			expect(dispatchSpy).not.toHaveBeenCalled();
			dispatchSpy.mockRestore();
		});

		it("surfaces a second CSRF failure without retrying again", async () => {
			const config: RequestConfigLike = { method: "post", headers: {} };
			const failure = { config, response: { status: 403, data: CSRF_FAILURE } };
			// Every replay fails the same way, as it would if the server kept refusing.
			mockInstance.request.mockImplementation(() => runResponseError(failure));

			await expect(runResponseError(failure)).rejects.toMatchObject({
				status: 403,
			});

			expect(mockInstance.request).toHaveBeenCalledTimes(1);
			expect(mockInstance.get).toHaveBeenCalledTimes(1);
		});

		it("does not retry a request already marked as retried", async () => {
			await expect(
				runResponseError({
					config: { method: "post", headers: {}, _csrfRetried: true },
					response: { status: 403, data: CSRF_FAILURE },
				})
			).rejects.toMatchObject({ status: 403 });

			expect(mockInstance.request).not.toHaveBeenCalled();
		});

		it("surfaces the original error when the token refresh fails", async () => {
			mockInstance.get.mockRejectedValue({ status: 0, message: "offline" });

			await expect(
				runResponseError({
					config: { method: "post", headers: {} },
					response: { status: 403, data: CSRF_FAILURE },
				})
			).rejects.toMatchObject({ status: 403 });

			expect(mockInstance.request).not.toHaveBeenCalled();
		});
	});

	describe("response interceptor - authentication handling", () => {
		it("logs out on 401 and drops the held token", async () => {
			await runRequest({ method: "post", headers: {} });
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);

			await expect(
				runResponseError({ response: { status: 401, data: {} } })
			).rejects.toMatchObject({ status: 401 });

			const event = dispatchSpy.mock.calls[0]?.[0] as CustomEvent;
			expect(event.type).toBe("auth:unauthorised");
			// The next write must fetch a new token
			await runRequest({ method: "post", headers: {} });
			expect(mockInstance.get).toHaveBeenCalledTimes(2);
			dispatchSpy.mockRestore();
		});

		it("calls a registered unauthorised handler on 401", async () => {
			const onUnauthorised = vi.fn();
			client.setUnauthorisedHandler(onUnauthorised);
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);

			await expect(
				runResponseError({ response: { status: 401 } })
			).rejects.toMatchObject({ status: 401 });

			expect(onUnauthorised).toHaveBeenCalledTimes(1);
			dispatchSpy.mockRestore();
		});

		it("logs out on an unauthenticated 403 (session expired)", async () => {
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);

			await expect(
				runResponseError({
					config: { method: "post", headers: {} },
					response: {
						status: 403,
						data: { detail: "Authentication credentials were not provided." },
					},
				})
			).rejects.toMatchObject({ status: 403 });

			const event = dispatchSpy.mock.calls[0]?.[0] as CustomEvent;
			expect(event.type).toBe("auth:unauthorised");
			expect(mockInstance.request).not.toHaveBeenCalled();
			dispatchSpy.mockRestore();
		});

		it("does NOT log out on a permission-denied 403", async () => {
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);

			await expect(
				runResponseError({
					response: {
						status: 403,
						data: {
							detail: "You do not have permission to perform this action.",
						},
					},
				})
			).rejects.toMatchObject({
				status: 403,
				message: "You do not have permission to perform this action.",
			});

			expect(dispatchSpy).not.toHaveBeenCalled();
			dispatchSpy.mockRestore();
		});

		it("does NOT log out on an origin rejection 403", async () => {
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);

			await expect(
				runResponseError({
					response: { status: 403, data: { detail: "Origin not permitted." } },
				})
			).rejects.toMatchObject({ status: 403 });

			expect(dispatchSpy).not.toHaveBeenCalled();
			dispatchSpy.mockRestore();
		});

		it("does NOT log out when the token fetch itself fails", async () => {
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);

			await expect(
				runResponseError({
					config: { headers: {}, _csrfTokenFetch: true },
					response: { status: 401, data: {} },
				})
			).rejects.toMatchObject({ status: 401 });
			await expect(
				runResponseError({
					config: { headers: {}, _csrfTokenFetch: true },
					response: {
						status: 403,
						data: { detail: "Authentication credentials were not provided." },
					},
				})
			).rejects.toMatchObject({ status: 403 });

			expect(dispatchSpy).not.toHaveBeenCalled();
			dispatchSpy.mockRestore();
		});

		it("does NOT log out on 500 server errors", async () => {
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);

			await expect(
				runResponseError({
					response: { status: 500, data: "<html>oops</html>" },
				})
			).rejects.toMatchObject({ status: 500 });

			expect(dispatchSpy).not.toHaveBeenCalled();
			dispatchSpy.mockRestore();
		});

		it("does NOT log out on network errors (no response)", async () => {
			const dispatchSpy = vi
				.spyOn(window, "dispatchEvent")
				.mockReturnValue(true);

			await expect(
				runResponseError({ request: {}, message: "Network Error" })
			).rejects.toMatchObject({ status: 0 });

			expect(dispatchSpy).not.toHaveBeenCalled();
			dispatchSpy.mockRestore();
		});
	});

	describe("error message formatting", () => {
		it("returns a generic message for 5xx errors", async () => {
			await expect(
				runResponseError({
					response: { status: 503, data: "<html>err</html>" },
				})
			).rejects.toMatchObject({
				status: 503,
				message: "A server error occurred. Please try again later.",
			});
		});

		it("uses the Django detail field", async () => {
			await expect(
				runResponseError({
					response: { status: 400, data: { detail: "Invalid request" } },
				})
			).rejects.toMatchObject({ status: 400, message: "Invalid request" });
		});

		it("uses the first non_field_errors entry", async () => {
			await expect(
				runResponseError({
					response: {
						status: 400,
						data: { non_field_errors: ["Bad combo", "Second"] },
					},
				})
			).rejects.toMatchObject({ status: 400, message: "Bad combo" });
		});

		it("maps Django field errors and surfaces the first one", async () => {
			await expect(
				runResponseError({
					response: {
						status: 400,
						data: { username: ["This field is required."] },
					},
				})
			).rejects.toMatchObject({
				status: 400,
				message: "username: This field is required.",
				fieldErrors: { username: ["This field is required."] },
			});
		});

		it("prefers a single error string over field mapping", async () => {
			await expect(
				runResponseError({
					response: { status: 400, data: { error: "Incorrect password" } },
				})
			).rejects.toMatchObject({ status: 400, message: "Incorrect password" });
		});

		it("uses short plain-string responses as the message", async () => {
			await expect(
				runResponseError({ response: { status: 400, data: "Something broke" } })
			).rejects.toMatchObject({ status: 400, message: "Something broke" });
		});

		it("ignores HTML string bodies and keeps the default message", async () => {
			await expect(
				runResponseError({
					response: { status: 400, data: "<!DOCTYPE html><html></html>" },
				})
			).rejects.toMatchObject({ status: 400, message: "An error occurred" });
		});

		it("falls back to a default message when there is no body", async () => {
			await expect(
				runResponseError({ response: { status: 400 } })
			).rejects.toMatchObject({ status: 400, message: "An error occurred" });
		});
	});

	describe("HTTP methods", () => {
		it("get returns response.data and forwards the config", async () => {
			const data = { id: 1 };
			mockInstance.get.mockResolvedValue({ data });

			const result = await client.get<typeof data>("users/1", {
				params: { expand: true },
			});

			expect(result).toEqual(data);
			expect(mockInstance.get).toHaveBeenCalledWith("users/1", {
				params: { expand: true },
			});
		});

		it("post returns response.data and forwards the body", async () => {
			const data = { ok: true };
			mockInstance.post.mockResolvedValue({ data });

			const result = await client.post<typeof data>("users/log-in", {
				username: "a",
			});

			expect(result).toEqual(data);
			expect(mockInstance.post).toHaveBeenCalledWith(
				"users/log-in",
				{ username: "a" },
				undefined
			);
		});

		it("put returns response.data", async () => {
			mockInstance.put.mockResolvedValue({ data: { updated: true } });
			const result = await client.put<{ updated: boolean }>("users/1", {});
			expect(result).toEqual({ updated: true });
		});

		it("patch returns response.data", async () => {
			mockInstance.patch.mockResolvedValue({ data: { patched: true } });
			const result = await client.patch<{ patched: boolean }>("users/1", {});
			expect(result).toEqual({ patched: true });
		});

		it("delete returns response.data", async () => {
			mockInstance.delete.mockResolvedValue({ data: { deleted: true } });
			const result = await client.delete<{ deleted: boolean }>("users/1");
			expect(result).toEqual({ deleted: true });
		});
	});

	describe("blob methods", () => {
		it("getBlob requests a blob response type", async () => {
			const blob = new Blob(["file"]);
			mockInstance.get.mockResolvedValue({ data: blob });

			const result = await client.getBlob("documents/1");

			expect(result).toBe(blob);
			expect(mockInstance.get).toHaveBeenCalledWith("documents/1", {
				responseType: "blob",
			});
		});

		it("postBlob requests a blob response type and forwards the body", async () => {
			const blob = new Blob(["pdf"]);
			mockInstance.post.mockResolvedValue({ data: blob });

			const result = await client.postBlob("documents/render", { id: 1 });

			expect(result).toBe(blob);
			expect(mockInstance.post).toHaveBeenCalledWith(
				"documents/render",
				{ id: 1 },
				{ responseType: "blob" }
			);
		});
	});

	describe("configuration", () => {
		it("exposes the raw axios instance", () => {
			expect(client.getRawClient()).toBe(mockInstance);
		});
	});
});
