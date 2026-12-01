import type { ReactNode } from "react";
import { Logo } from "@/components/Logo";

/** Pages anyone can open: sign in, sign up and public status pages. */
export default function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <header className="mx-auto flex max-w-3xl items-center px-5 py-5">
        <Logo />
      </header>
      <main className="mx-auto max-w-3xl px-5 pb-12">{children}</main>
    </>
  );
}
