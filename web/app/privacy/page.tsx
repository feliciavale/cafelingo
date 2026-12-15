import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Privacy Policy | Cafélingo",
  description: "What Cafélingo does with your location, searches and reports.",
};

const LAST_UPDATED = "15 December 2026";
const REPO_URL = "https://github.com/feliciavale/cafelingo";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold text-[#3b2418]">{title}</h2>
      <div className="space-y-3 text-[15px] leading-relaxed text-[#5a3a2a]">{children}</div>
    </section>
  );
}

const linkClass = "text-[#7f2503] underline underline-offset-2 hover:opacity-80";

export default function PrivacyPage() {
  return (
    <div className="min-h-dvh bg-[#f5f4f2]">
      <header className="border-b border-[#e4ded3]">
        <div className="mx-auto flex max-w-2xl items-center gap-3 px-5 py-3">
          <Link href="/" className="flex items-center gap-3" aria-label="Back to the map">
            <Image src="/cafelingo_icon.png" alt="" width={44} height={44} className="h-11 w-11" />
            <span className="font-display text-xl text-[#7f2503]">Cafélingo</span>
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-2xl space-y-8 px-5 py-10">
        <div className="space-y-2">
          <h1 className="text-2xl font-bold text-[#3b2418]">Privacy Policy</h1>
          <p className="text-sm text-[#8a7566]">Last updated: {LAST_UPDATED}</p>
          <p className="text-[15px] leading-relaxed text-[#5a3a2a]">
            Cafélingo is a map of cafes in Jabodetabek. This page explains what happens to the information you
            give the site while you use it. There are no accounts, so we do not ask for your name, email or
            password.
          </p>
        </div>

        <Section title="Your location">
          <p>
            Your location is only used when you press &quot;Use my location&quot;, and only after your browser
            asks for your permission. It is sent to our server to find the cafes near you and is not stored by
            Cafélingo. You can turn location access off at any time in your browser settings and still search by
            area name instead.
          </p>
        </Section>

        <Section title="Searches">
          <p>
            When you type an area or street name, the text is sent to our server, which looks it up in our own
            list of areas. To find streets and buildings, the text is also sent to{" "}
            <a href="https://photon.komoot.io" className={linkClass} target="_blank" rel="noreferrer">
              Photon
            </a>
            , a free place search service run by komoot. We do not keep a history of what you search for.
          </p>
        </Section>

        <Section title="The map">
          <p>
            The map images are loaded by your browser directly from{" "}
            <a href="https://openfreemap.org" className={linkClass} target="_blank" rel="noreferrer">
              OpenFreeMap
            </a>
            . Like any website you load something from, OpenFreeMap receives your IP address and which part of the
            map you are looking at.
          </p>
        </Section>

        <Section title="Problem reports">
          <p>
            If you use &quot;Report a problem with this cafe&quot;, we save the cafe, the reason you picked, your
            note (if you write one) and the time of the report. Reports are stored in our database, which is
            hosted by Supabase, and are only used to fix the cafe data. They are not shown to other visitors.
          </p>
          <p>Please do not put personal information, such as your name or phone number, in the note.</p>
          <p>
            To limit spam, our server briefly keeps the IP address that sent a report in memory. It is not saved
            with the report.
          </p>
        </Section>

        <Section title="Hosting">
          <p>
            The site runs on{" "}
            <a href="https://vercel.com" className={linkClass} target="_blank" rel="noreferrer">
              Vercel
            </a>{" "}
            and the database on{" "}
            <a href="https://supabase.com" className={linkClass} target="_blank" rel="noreferrer">
              Supabase
            </a>{" "}
            (Singapore region). Like most web hosts, they keep short-term technical logs of requests to keep the
            service running, and these can include your IP address and the address of the page or search request.
          </p>
        </Section>

        <Section title="Cookies and tracking">
          <p>Cafélingo does not use cookies, analytics or advertising trackers, and it does not sell any data.</p>
        </Section>

        <Section title="Links to other sites">
          <p>
            The &quot;Directions&quot; and &quot;Instagram&quot; buttons open Google Maps and Instagram. What
            happens there is covered by their own privacy policies.
          </p>
        </Section>

        <Section title="Changes">
          <p>
            If what the site does with your information changes, this page will be updated and the date at the top
            will change.
          </p>
        </Section>

        <Section title="Contact">
          <p>
            Questions about this policy can be raised on the project&apos;s{" "}
            <a href={`${REPO_URL}/issues`} className={linkClass} target="_blank" rel="noreferrer">
              GitHub page
            </a>
            . To correct a cafe, use the report button on that cafe.
          </p>
        </Section>

        <p className="border-t border-[#e4ded3] pt-6 text-sm">
          <Link href="/" className={linkClass}>
            Back to the map
          </Link>
        </p>
      </main>
    </div>
  );
}
