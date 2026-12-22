"use client";
import { useState, type FormEvent } from "react";
import { a } from "@/lib/admin-strings";
import { ApiError, type AdminApi, type AdminMe } from "./api";

export function Login({ api, onLogin, notice }: { api: AdminApi; onLogin: (me: AdminMe) => void; notice?: string }) {
  const [error, setError] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      onLogin(await api.login(String(f.get("username")), String(f.get("password"))));
    } catch (err) {
      setError(err instanceof ApiError && err.status === 429 ? a.login.locked : a.login.failed);
    }
  }
  return (
    <main id="main" className="wrap admin">
      <h1 className="headline">{a.login.heading}</h1>
      <form onSubmit={submit} className="admin-form">
        <label>{a.login.username}<input name="username" type="text" autoComplete="username" required maxLength={64} /></label>
        <label>{a.login.password}<input name="password" type="password" autoComplete="current-password" required maxLength={256} /></label>
        {notice && !error && <p role="alert" className="admin-error">{notice}</p>}
        {error && <p role="alert" className="admin-error">{error}</p>}
        <button type="submit" className="btn">{a.login.submit}</button>
      </form>
    </main>
  );
}
