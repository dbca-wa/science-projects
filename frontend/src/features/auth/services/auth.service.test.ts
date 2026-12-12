import { describe, it, expect, vi, beforeEach, type Mock } from "vitest";
import { logInOrdinary, logOut, getSSOMe } from "./auth.service";
import { apiClient } from "@/shared/services/api/client.service";

vi.mock("@/shared/services/api/client.service", () => ({
	apiClient: {
		get: vi.fn(),
		post: vi.fn(),
		refreshCsrfToken: vi.fn(),
		clearCsrfToken: vi.fn(),
	},
}));

describe("auth.service", () => {
	beforeEach(() => {
		vi.clearAllMocks();
	});

	describe("logInOrdinary", () => {
		it("should fetch a CSRF token then POST credentials to login endpoint", async () => {
			const mockResponse = { ok: true, token: "abc" };
			(apiClient.refreshCsrfToken as Mock).mockResolvedValue("token");
			(apiClient.post as Mock).mockResolvedValue(mockResponse);

			const result = await logInOrdinary({
				username: "testuser",
				password: "testpass",
			});

			// Token fetched before the POST and again after the session changes
			expect(apiClient.refreshCsrfToken).toHaveBeenCalledTimes(2);
			// Second call: POST with credentials
			expect(apiClient.post).toHaveBeenCalledWith("users/log-in", {
				username: "testuser",
				password: "testpass",
			});
			expect(result).toEqual(mockResponse);
		});

		it("should throw when response is not ok", async () => {
			(apiClient.refreshCsrfToken as Mock).mockResolvedValue("token");
			(apiClient.post as Mock).mockResolvedValue({ ok: false });

			await expect(
				logInOrdinary({ username: "bad", password: "creds" })
			).rejects.toThrow("Please check your credentials and try again.");
		});
	});

	describe("logOut", () => {
		it("should POST to logout endpoint", async () => {
			const mockResponse = { ok: "logged out" };
			(apiClient.post as Mock).mockResolvedValue(mockResponse);

			const result = await logOut();

			expect(apiClient.post).toHaveBeenCalledWith("users/log-out");
			expect(apiClient.clearCsrfToken).toHaveBeenCalledTimes(1);
			expect(result).toEqual(mockResponse);
		});
	});

	describe("getSSOMe", () => {
		it("should GET current user from me endpoint", async () => {
			const mockUser = { id: 1, username: "ssouser" };
			(apiClient.get as Mock).mockResolvedValue(mockUser);

			const result = await getSSOMe();

			expect(apiClient.get).toHaveBeenCalledWith("users/me");
			expect(result).toEqual(mockUser);
		});
	});
});
