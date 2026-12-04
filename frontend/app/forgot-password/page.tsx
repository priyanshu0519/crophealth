"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Satellite } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [stage, setStage] = useState<"request" | "reset" | "done">("request");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const requestReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiRequest<{ message: string; dev_reset_token?: string | null }>("/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      setMessage(res.message);
      if (res.dev_reset_token) {
        setToken(res.dev_reset_token);
      }
      setStage("reset");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to request reset.");
    }
  };

  const submitReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiRequest<{ message: string }>("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, new_password: newPassword }),
      });
      setMessage(res.message);
      setStage("done");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Reset failed.");
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-canopy-950 px-4 py-12">
      <div className="w-full max-w-md space-y-5">
        <Link href="/" className="flex items-center justify-center gap-2 text-white">
          <Satellite className="h-6 w-6 text-emerald-300" />
          <span className="text-lg font-bold">CanopySight</span>
        </Link>

        <Card>
          <CardHeader>
            <CardTitle>Password Recovery</CardTitle>
            <CardDescription>Request a time-limited password reset token and set a new password.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {error && <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700">{error}</div>}
            {message && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
                {message}
              </div>
            )}

            {stage === "request" && (
              <form onSubmit={requestReset} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="email">Account Email</Label>
                  <Input
                    id="email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                  />
                </div>
                <Button type="submit" className="w-full">
                  Send Reset Instructions
                </Button>
              </form>
            )}

            {stage === "reset" && (
              <form onSubmit={submitReset} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="token">Reset Token</Label>
                  <Input id="token" required value={token} onChange={(e) => setToken(e.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="newPassword">New Password</Label>
                  <Input
                    id="newPassword"
                    type="password"
                    required
                    minLength={10}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                  />
                </div>
                <Button type="submit" className="w-full">
                  Reset Password
                </Button>
              </form>
            )}

            {stage === "done" && (
              <Button asChild className="w-full">
                <Link href="/login">Return to Sign In</Link>
              </Button>
            )}

            <p className="text-center text-xs text-muted-foreground">
              <Link href="/login" className="text-canopy-800 hover:underline">
                Back to sign in
              </Link>
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
