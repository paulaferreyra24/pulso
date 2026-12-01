import Link from "next/link";
import type { ReactNode } from "react";
import { logOut } from "@/app/actions";
import { Logo } from "@/components/Logo";

/** The signed-in app. Pages redirect to /login when there is no valid session. */
export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <header className="border-b border-line bg-card">
        <nav className="mx-auto flex max-w-5xl items-center justify-between px-5 py-3.5">
          <Logo />
          <div className="flex items-center gap-5 text-sm text-muted">
            <Link href="/" className="hover:text-fg">
              Monitors
            </Link>
            <Link href="/settings" className="hover:text-fg">
              Settings
            </Link>
            <form action={logOut}>
              <button className="hover:text-fg">Log out</button>
            </form>
          </div>
        </nav>
      </header>
      <main className="mx-auto max-w-5xl px-5 py-8">{children}</main>
    </>
  );
}
