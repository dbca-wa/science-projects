import type { IUserMe } from "@/shared/types/user.types";
import { BaseStore, type BaseStoreState } from "@/app/stores/base.store";
import { logger } from "@/shared/services/logger.service";
import { makeObservable, observable, computed, action } from "mobx";
import { getSSOMe } from "@/features/auth/services/auth.service";
import { apiClient, type ApiError } from "@/shared/services/api/client.service";

interface AuthStoreState extends BaseStoreState {
	isAuthenticated: boolean;
}

// Note: Potentially give access to rootstore to impact other stores
export class AuthStore extends BaseStore<AuthStoreState> {
	user: IUserMe | null = null;
	private onUnauthorised = this.handleUnauthorised.bind(this);

	constructor() {
		super({
			isAuthenticated: false,
			loading: false,
			error: null,
			initialised: false,
		});

		// methods specific to AuthStore
		// BaseStore already declared its own observables
		makeObservable(this, {
			// Observable properties (new to AuthStore)
			user: observable,
			isSuperuser: computed,
			setUser: action,
			initialise: action,
			login: action,
			logout: action,
			handleUnauthorised: action,
			reset: action,
			dispose: action,
		});

		if (typeof window !== "undefined") {
			window.addEventListener("auth:unauthorised", this.onUnauthorised);
		}
	}

	/**
	 * @returns True if user is authenticate. Simple.
	 */
	get isAuthenticated() {
		return this.state.isAuthenticated;
	}

	/**
	 * @returns True if authenticated user is a superuser. Computed.
	 */
	get isSuperuser() {
		return !!this.user?.is_superuser;
	}

	/**
	 * Sets the current user and updates authentication state.
	 */
	setUser(user: IUserMe | null) {
		this.user = user;
		this.state.isAuthenticated = !!user;
	}

	/**
	 * Initialises auth store by validating the session with the backend.
	 *
	 * IMPORTANT: This method calls getSSOMe() directly rather than using a
	 * TanStack Query hook. This is intentional — the auth store initialises
	 * in main.tsx's initialiseApp() BEFORE createRoot() is called, so no
	 * React context exists yet. TanStack Query hooks (useQuery, etc.) require
	 * a QueryClientProvider ancestor in the React tree, which is unavailable
	 * at this point.
	 *
	 * Refactoring to a React-level initialisation (e.g. a top-level query
	 * in main.tsx) is not feasible because downstream prefetch logic depends
	 * on the auth result — we must know whether the user is authenticated
	 * before deciding whether to prefetch branches and business areas. Moving
	 * auth into the React tree would require rendering a loading state before
	 * any route content, adding complexity for no practical benefit.
	 *
	 * Neither the session cookie (HttpOnly) nor the CSRF cookie (host-only, so
	 * unreadable from the profiles host) can be used to infer a session. The
	 * GET users/me call is the single source of truth.
	 */
	async initialise() {
		logger.info("Auth store initialising");

		// Always validate with the backend. The SSO middleware authenticates the
		// user on the first request and sets the session cookie if none exists.
		try {
			const user = await getSSOMe();
			this.user = user;
			this.state.isAuthenticated = true;
			logger.info("Session validated successfully", {
				userId: user.id,
				username: user.username,
			});
		} catch (error) {
			// Check if it's an auth error (401/403) or network error
			const isApiError =
				error && typeof error === "object" && "status" in error;

			if (isApiError) {
				const apiError = error as ApiError;
				if (apiError.status === 401 || apiError.status === 403) {
					// Auth error - clear session
					logger.warn("Session invalid - clearing auth state", {
						status: apiError.status,
					});
					this.logout();
				} else {
					// Other API error - assume not authenticated
					logger.error("Session validation error", {
						status: apiError.status,
						message: apiError.message,
					});
					this.state.isAuthenticated = false;
				}
			} else {
				// Network error - assume not authenticated
				logger.error("Network error during session validation", { error });
				this.state.isAuthenticated = false;
			}
		} finally {
			this.state.initialised = true;
			logger.info("Auth store initialised", {
				isAuthenticated: this.state.isAuthenticated,
				hasUser: !!this.user,
			});
		}
	}

	/**
	 * Marks user as logged in.
	 */
	login() {
		this.state.isAuthenticated = true;
		logger.info("User flagged as logged in");
	}

	/**
	 * Logs out user and discards the in-memory CSRF token.
	 */
	logout() {
		this.state.isAuthenticated = false;
		this.user = null;
		// The session cookie is HttpOnly and is expired by the backend on logout.
		// The in-memory CSRF token belongs to the ended session.
		apiClient.clearCsrfToken();
		logger.info("User logged out");
	}

	/**
	 * Handles unauthorised event by logging out user.
	 */
	handleUnauthorised() {
		this.logout();
	}

	/**
	 * Resets store to initial state.
	 */
	reset() {
		this.state.isAuthenticated = false;
		this.user = null;
		this.state.loading = false;
		this.state.error = null;
		this.state.initialised = false;
		logger.info("Auth store reset");
	}

	/**
	 * Performs cleanup when store is disposed.
	 */
	async dispose() {
		if (typeof window !== "undefined") {
			window.removeEventListener("auth:unauthorised", this.onUnauthorised);
		}
		this.reset();
	}
}
