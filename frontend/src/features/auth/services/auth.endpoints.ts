import { CSRF_TOKEN_ENDPOINT } from "@/shared/constants";

export const AUTH_ENDPOINTS = {
	ME: "users/me",
	LOGIN: "users/log-in",
	LOGOUT: "users/log-out",
	CSRF_TOKEN: CSRF_TOKEN_ENDPOINT,
} as const;
