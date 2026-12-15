"use client";

import Link from "next/link";
import { useState } from "react";

const REASONS = [
  { value: "wrong_location", label: "Wrong location on the map" },
  { value: "closed", label: "Permanently closed" },
  { value: "not_a_cafe", label: "Not a cafe" },
  { value: "other", label: "Something else" },
] as const;

type Props = { cafeId: string; cafeName: string };

export default function ReportProblem({ cafeId, cafeName }: Props) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<string>("wrong_location");
  const [note, setNote] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [message, setMessage] = useState("");

  if (state === "sent") {
    return <p className="mt-3 text-xs text-[#5a3a2a]">Thanks, your report was sent.</p>;
  }

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="mt-3 text-xs text-[#8a7566] underline underline-offset-2 hover:text-[#7f2503]"
      >
        Report a problem with this cafe
      </button>
    );
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setState("sending");
    try {
      const res = await fetch("/api/report", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cafeId, cafeName, reason, note }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.error ?? "Could not send the report");
      setState("sent");
    } catch (err) {
      setState("error");
      setMessage(err instanceof Error ? err.message : "Could not send the report");
    }
  };

  return (
    <form onSubmit={submit} className="mt-3 space-y-2 border-t border-[#e4ded3] pt-3">
      <fieldset className="space-y-1">
        <legend className="mb-1 text-xs font-semibold text-[#3b2418]">What is wrong?</legend>
        {REASONS.map((r) => (
          <label key={r.value} className="flex items-center gap-2 text-sm text-[#5a3a2a]">
            <input
              type="radio"
              name="reason"
              value={r.value}
              checked={reason === r.value}
              onChange={() => setReason(r.value)}
              className="accent-[#7f2503]"
            />
            {r.label}
          </label>
        ))}
      </fieldset>
      <textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        maxLength={500}
        rows={2}
        placeholder="Optional: where is it really, or what changed?"
        className="w-full rounded-md border border-[#d9d1c4] bg-white px-3 py-2 text-base md:text-sm text-[#3b2418] placeholder:text-[#b3a396] outline-none focus:border-[#7f2503]"
      />
      <p className="text-[11px] leading-snug text-[#8a7566]">
        Please don&apos;t include personal information.{" "}
        <Link href="/privacy" className="underline underline-offset-2 hover:text-[#7f2503]">
          How reports are used
        </Link>
      </p>
      {state === "error" && <p className="text-xs text-[#b0412a]">{message}</p>}
      <div className="flex gap-2">
        <button
          type="submit"
          disabled={state === "sending"}
          className="rounded-md bg-[#7f2503] px-3 py-1.5 text-xs font-semibold text-[#f5f4f2] disabled:opacity-60"
        >
          {state === "sending" ? "Sending…" : "Send report"}
        </button>
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="rounded-md border border-[#d9d1c4] px-3 py-1.5 text-xs font-semibold text-[#5a3a2a]"
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
