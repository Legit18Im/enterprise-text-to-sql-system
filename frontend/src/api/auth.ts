import api from "./client";

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

/**
 * POST /auth/login  — JSON body with { email, password }
 * The backend uses a custom UserLoginRequest (Pydantic), NOT OAuth2PasswordRequestForm.
 */
export async function login(email: string, password: string): Promise<TokenResponse> {
  const res = await api.post<TokenResponse>("/auth/login", { email, password });
  console.log("Login status code:", res.status);
  return res.data;
}

