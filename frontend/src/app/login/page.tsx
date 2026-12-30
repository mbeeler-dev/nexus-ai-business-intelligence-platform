"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Me } from "@/lib/types";

export default function LoginPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const signIn = useMutation({
    mutationFn: (credentials: { email: string; password: string } | null) =>
      credentials
        ? api<Me>("/auth/login", { method: "POST", body: credentials })
        : api<Me>("/auth/demo", { method: "POST" }),
    onSuccess: (me) => {
      queryClient.clear();
      queryClient.setQueryData(["me"], me);
      router.replace("/");
    },
  });

  return (
    <main className="grid min-h-dvh place-items-center bg-[radial-gradient(60rem_32rem_at_50%_-8rem,color-mix(in_srgb,var(--primary)_16%,transparent),transparent)] p-4">
      <div className="w-full max-w-sm">
        <Logo />
        <h1 className="mt-8 text-2xl font-semibold text-balance">
          Every number, traced to the data behind it
        </h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Look around with Apex Performance Supply, a fictional auto parts store with two years of
          synthetic history. The demo is read-only and needs no account.
        </p>
        <Button
          className="mt-6 w-full"
          disabled={signIn.isPending}
          onClick={() => signIn.mutate(null)}
        >
          Explore the demo
        </Button>

        <form
          className="mt-8 space-y-4 border-t pt-6"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            signIn.mutate({
              email: String(form.get("email")),
              password: String(form.get("password")),
            });
          }}
        >
          <h2 className="text-sm font-semibold">Sign in to your workspace</h2>
          <label className="block text-[13px]">
            Email
            <Input name="email" type="email" autoComplete="username" required className="mt-1.5" />
          </label>
          <label className="block text-[13px]">
            Password
            <Input
              name="password"
              type="password"
              autoComplete="current-password"
              required
              className="mt-1.5"
            />
          </label>
          <Button type="submit" variant="outline" className="w-full" disabled={signIn.isPending}>
            Sign in
          </Button>
        </form>
        <p role="alert" className="mt-4 min-h-5 text-sm text-destructive">
          {signIn.error?.message}
        </p>
      </div>
    </main>
  );
}
