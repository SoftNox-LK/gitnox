import { createFileRoute } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { KeyRound, ShieldCheck, TerminalSquare } from "lucide-react";
import { LiveShell } from "@/components/live-shell";

export const Route = createFileRoute("/")({ component: Home });

const COMMANDS = [
  ["login", "Store a PAT, land at /, and list your repositories."],
  ["ls, cd, pwd, cat", "Move through repositories and their files. cd .. climbs back."],
  ["settings [repo]", "See visibility, description, homepage, issues, and wiki, then pick one."],
  ["visibility [repo] public", "Inside a repo the name is optional. From anywhere, naming one wins."],
  ["create <repo>", "Asks public or private when you leave that off."],
  ["add_contributor / remove", "Invite or remove someone. Changes ask y/N."],
  ["delete [repo]", "Confirm phrase, then type delete <repo>. Nothing is sent before that."],
  ["transfer [repo] <owner>", "Same two steps. You retype transfer <repo> <owner>."],
  ["token", "Shows your login, token type, and PIN. Never prints the token. Can replace it."],
  ["phrase", "Set the local confirm phrase. It is not your GitHub password."],
  ["exit, quit", "Leave the shell. Ctrl+D does the same. Ctrl+C does not."],
];

function Home() {
  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-4 py-8 sm:px-6 sm:py-12">
      <header className="grid items-end gap-8 lg:grid-cols-[1.4fr_0.8fr]">
        <div className="flex flex-col gap-4">
          <p className="text-sm font-semibold tracking-widest text-copper">GITHUB SHELL</p>
          <h1 className="text-5xl font-semibold tracking-tight sm:text-6xl">gitnox</h1>
          <p className="max-w-xl text-lg leading-7 text-muted">
            The first time, choose Login or paste an access token. Login opens GitHub in the browser,
            where two-factor is handled. Then pick a 4-digit PIN. Next time, gitnox asks for that PIN,
            welcomes you, and lists your repositories.
          </p>
        </div>
        <dl className="grid gap-3">
          <Fact
            icon={<TerminalSquare aria-hidden="true" className="size-5" />}
            title="PIN on the next launch"
            body="After the first sign-in, gitnox asks for the 4-digit PIN and shows each digit as *. Then it lists repositories."
          />
          <Fact
            icon={<KeyRound aria-hidden="true" className="size-5" />}
            title="No config file to write"
            body="The token goes to the OS keyring, or to ~/.gitnox/config.json at mode 0600 when the keyring is unavailable."
          />
          <Fact
            icon={<ShieldCheck aria-hidden="true" className="size-5" />}
            title="Delete asks twice"
            body="A local confirm phrase, then you type delete reponame. A saved token cannot pop GitHub's authenticator."
          />
        </dl>
      </header>

      <LiveShell />

      <section className="grid gap-6 lg:grid-cols-[1fr_0.85fr]">
        <div className="flex flex-col gap-4">
          <h2 className="text-2xl font-semibold">Commands</h2>
          <ul className="flex flex-col divide-y divide-line border-y border-line">
            {COMMANDS.map(([usage, summary]) => (
              <li key={usage} className="flex flex-col gap-1 py-3 sm:flex-row sm:gap-6">
                <code className="font-mono text-sm text-accent sm:w-64 sm:shrink-0">{usage}</code>
                <span className="text-sm leading-6 text-muted">{summary}</span>
              </li>
            ))}
          </ul>
          <p className="text-sm leading-6 text-muted">
            Permissions for add_contributor: pull, push, admin, maintain, triage. Install the same
            shell anywhere with <code className="font-mono text-fg">pipx install gitnox</code>.
            Token scopes: repo, delete_repo, and admin:org when you transfer into an organization.
          </p>
        </div>
        <aside className="flex flex-col gap-4 rounded-shell border border-line bg-surface p-5">
          <h2 className="text-2xl font-semibold">From a checkout</h2>
          <pre className="overflow-x-auto rounded-shell bg-bg p-4 font-mono text-sm leading-6 text-fg">
            <code>{`pipx install .\ngitnox\n2\nPIN`}</code>
          </pre>
          <ol className="flex list-decimal flex-col gap-3 pl-5 text-sm leading-6 text-muted">
            <li>First launch: 1 Login opens GitHub in the browser, or 2 Access token takes a paste.</li>
            <li>Choose a 4-digit PIN. Each digit shows as *. The next gitnox asks for that PIN and continues as you.</li>
            <li>The welcome screen says welcome to gitnox, developed by SoftNox, then lists repositories.</li>
            <li>delete still asks for your confirm phrase, then the line delete widget.</li>
          </ol>
          <p className="text-sm leading-6 text-muted">
            Changes such as visibility ask y/N. The shell still opens with a bad token, no network,
            or stray flags, and returns to the prompt after every error.
          </p>
        </aside>
      </section>
    </main>
  );
}

function Fact({
  icon,
  title,
  body,
}: {
  icon: ReactNode;
  title: string;
  body: string;
}) {
  return (
    <div className="flex gap-3 rounded-shell border border-line bg-surface px-4 py-3">
      <span className="mt-0.5 text-accent">{icon}</span>
      <div>
        <dt className="font-semibold">{title}</dt>
        <dd className="text-sm leading-6 text-muted">{body}</dd>
      </div>
    </div>
  );
}
