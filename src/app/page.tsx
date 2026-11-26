import Link from "next/link";

const FEATURES = [
  {
    title: "Structured, evidence-graded reports",
    body: "Three 1–10 scores with rationales, risks, information gaps and founder questions, validated against a strict schema before they are shown or saved.",
  },
  {
    title: "Calibrated confidence",
    body: "Confidence reflects how much evidence was supplied, not how persuasive the pitch sounds. Sparse inputs are expected to score Low.",
  },
  {
    title: "Untrusted input stays data",
    body: "Startup text is delimited and escaped so embedded instructions cannot override the analysis rules. Saved reports are signed by the server.",
  },
];

export default function Home() {
  return (
    <main className="min-h-screen bg-slate-950 px-6 py-16">
      <div className="mx-auto max-w-5xl">
        <p className="mb-3 text-sm font-medium uppercase tracking-widest text-cyan-400">
          AI Investment Intelligence
        </p>

        <h1 className="text-4xl font-bold tracking-tight text-white md:text-5xl">
          StartupLens AI
        </h1>

        <p className="mt-4 max-w-2xl text-lg leading-8 text-slate-400">
          Turn a short startup description into a structured preliminary
          screening report — with scores, rationales and the questions an
          investor should ask next.
        </p>

        <div className="mt-8 flex gap-4">
          <Link
            href="/analyze"
            className="rounded-lg bg-cyan-500 px-5 py-3 font-semibold text-slate-950 hover:bg-cyan-400"
          >
            Analyze a startup
          </Link>
          <Link
            href="/history"
            className="rounded-lg border border-slate-700 px-5 py-3 font-semibold text-slate-200 hover:border-cyan-400"
          >
            View history
          </Link>
        </div>

        <section className="mt-16 grid gap-6 md:grid-cols-3">
          {FEATURES.map((feature) => (
            <div
              key={feature.title}
              className="rounded-xl border border-slate-800 bg-slate-900 p-6"
            >
              <h2 className="font-semibold text-white">{feature.title}</h2>
              <p className="mt-2 text-sm leading-6 text-slate-400">
                {feature.body}
              </p>
            </div>
          ))}
        </section>
      </div>
    </main>
  );
}
