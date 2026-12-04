"use client";

import React, { useEffect, useState } from "react";
import { Activity, KeyRound, Shield, UserCog } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { apiRequest, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { AuditLogItem, SystemHealth, UserPublic } from "@/types/api";

export default function SettingsAdminPage() {
  const { user, refreshUser, hasPermission } = useAuth();
  const isAdmin = user?.role_name === "admin";

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [organization, setOrganization] = useState(user?.organization || "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [adminUsers, setAdminUsers] = useState<UserPublic[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [health, setHealth] = useState<SystemHealth | null>(null);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name);
      setOrganization(user.organization || "");
    }
  }, [user]);

  useEffect(() => {
    if (!isAdmin) return;
    if (hasPermission("admin:users")) {
      apiRequest<UserPublic[]>("/admin/users").then(setAdminUsers).catch(() => {});
    }
    if (hasPermission("admin:audit")) {
      apiRequest<AuditLogItem[]>("/admin/audit-logs").then(setAuditLogs).catch(() => {});
    }
    if (hasPermission("admin:health")) {
      apiRequest<SystemHealth>("/admin/health").then(setHealth).catch(() => {});
    }
  }, [isAdmin, hasPermission]);

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      await apiRequest("/users/me", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName, organization: organization || null }),
      });
      await refreshUser();
      setStatusMsg("Profile updated.");
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Failed to update profile.");
    }
  };

  const updatePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      await apiRequest("/users/me/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      setCurrentPassword("");
      setNewPassword("");
      setStatusMsg("Password updated securely.");
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Password change failed.");
    }
  };

  const toggleUserRole = async (target: UserPublic, newRole: "admin" | "analyst" | "viewer") => {
    try {
      const updated = await apiRequest<UserPublic>(`/admin/users/${target.id}`, {
        method: "PATCH",
        body: JSON.stringify({ role_name: newRole }),
      });
      setAdminUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
    } catch {
      // ignore
    }
  };

  return (
    <AppShell
      title="Settings & Governance"
      subtitle="Account security, role-based access control, audit logs, and runtime diagnostics"
    >
      {statusMsg && (
        <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700">{errorMsg}</div>
      )}

      <Tabs defaultValue="profile">
        <TabsList>
          <TabsTrigger value="profile">Profile &amp; Security</TabsTrigger>
          {isAdmin && <TabsTrigger value="users">User Management</TabsTrigger>}
          {isAdmin && <TabsTrigger value="audit">Audit Logs</TabsTrigger>}
          {isAdmin && <TabsTrigger value="health">System Health</TabsTrigger>}
        </TabsList>

        <TabsContent value="profile">
          <div className="grid gap-6 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <UserCog className="h-4 w-4 text-canopy-700" />
                  Profile Details
                </CardTitle>
                <CardDescription>
                  Role: <span className="font-semibold capitalize">{user?.role_name}</span> • {user?.email}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={saveProfile} className="space-y-3">
                  <div className="space-y-1">
                    <Label>Full Name</Label>
                    <Input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
                  </div>
                  <div className="space-y-1">
                    <Label>Organization</Label>
                    <Input value={organization} onChange={(e) => setOrganization(e.target.value)} />
                  </div>
                  <Button type="submit">Save Profile</Button>
                </form>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <KeyRound className="h-4 w-4 text-canopy-700" />
                  Change Password (Argon2id)
                </CardTitle>
                <CardDescription>Minimum 10 characters with uppercase, lowercase, and numeric digits</CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={updatePassword} className="space-y-3">
                  <div className="space-y-1">
                    <Label>Current Password</Label>
                    <Input
                      type="password"
                      required
                      value={currentPassword}
                      onChange={(e) => setCurrentPassword(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label>New Password</Label>
                    <Input
                      type="password"
                      required
                      minLength={10}
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                    />
                  </div>
                  <Button type="submit">Update Password</Button>
                </form>
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        {isAdmin && (
          <TabsContent value="users">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Shield className="h-4 w-4 text-canopy-700" />
                  Registered Users &amp; Roles
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="py-2 pr-3 font-medium">Name</th>
                        <th className="py-2 pr-3 font-medium">Email</th>
                        <th className="py-2 pr-3 font-medium">Role</th>
                        <th className="py-2 font-medium">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {adminUsers.map((u) => (
                        <tr key={u.id}>
                          <td className="py-2.5 pr-3 font-medium">{u.full_name}</td>
                          <td className="py-2.5 pr-3 font-mono">{u.email}</td>
                          <td className="py-2.5 pr-3">
                            <select
                              className="rounded border border-input bg-white px-2 py-1 text-xs"
                              value={u.role_name}
                              onChange={(e) => toggleUserRole(u, e.target.value as "admin" | "analyst" | "viewer")}
                            >
                              <option value="viewer">viewer</option>
                              <option value="analyst">analyst</option>
                              <option value="admin">admin</option>
                            </select>
                          </td>
                          <td className="py-2.5">
                            <Badge variant={u.is_active ? "success" : "destructive"}>
                              {u.is_active ? "Active" : "Disabled"}
                            </Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          </TabsContent>
        )}

        {isAdmin && (
          <TabsContent value="audit">
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Security &amp; Activity Audit Logs</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="max-h-96 overflow-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="py-2 pr-3">Time</th>
                        <th className="py-2 pr-3">User</th>
                        <th className="py-2 pr-3">Action</th>
                        <th className="py-2 pr-3">Resource</th>
                        <th className="py-2">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {auditLogs.map((log) => (
                        <tr key={log.id}>
                          <td className="py-2 pr-3 font-mono">{log.created_at.slice(0, 19).replace("T", " ")}</td>
                          <td className="py-2 pr-3">{log.user_email || "anonymous"}</td>
                          <td className="py-2 pr-3 font-mono">{log.action}</td>
                          <td className="py-2 pr-3">{log.resource_type}</td>
                          <td className="py-2">
                            <Badge variant={log.status === "success" ? "success" : "destructive"}>{log.status}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          </TabsContent>
        )}

        {isAdmin && (
          <TabsContent value="health">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm">
                  <Activity className="h-4 w-4 text-canopy-700" />
                  Backend &amp; Geospatial Pipeline Health
                </CardTitle>
              </CardHeader>
              <CardContent>
                {health ? (
                  <div className="grid gap-3 text-xs sm:grid-cols-3">
                    <div className="rounded-lg border border-border p-3">
                      <p className="text-muted-foreground">Database Dialect</p>
                      <p className="mt-1 font-mono font-semibold">
                        {health.database_dialect} (PostGIS: {health.postgis_enabled ? "Yes" : "SQLite Dev Mode"})
                      </p>
                      <p className="mt-1 text-[11px] text-muted-foreground">
                        DB Ping: {health.database_connected === false ? "Error" : "Connected"}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border p-3">
                      <p className="text-muted-foreground">Object Storage &amp; Queue</p>
                      <p className="mt-1 font-mono font-semibold">
                        {health.storage_backend} / {health.task_backend}
                      </p>
                      <p className="mt-1 text-[11px] text-muted-foreground">
                        Storage: {health.storage_connected === false ? "Error" : "Ready"}
                        {health.redis_connected !== null && health.redis_connected !== undefined
                          ? ` • Redis: ${health.redis_connected ? "OK" : "Down"}`
                          : ""}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border p-3">
                      <p className="text-muted-foreground">ML &amp; Raster Runtime</p>
                      <p className="mt-1 font-mono font-semibold">
                        {health.ml_runtime} / {health.raster_backend}
                      </p>
                      <p className="mt-1 text-[11px] text-muted-foreground">
                        Weights: {health.ml_weights_loaded ? "Loaded" : "Exploratory Baseline"}
                      </p>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-muted-foreground">Loading system health...</p>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        )}
      </Tabs>
    </AppShell>
  );
}
