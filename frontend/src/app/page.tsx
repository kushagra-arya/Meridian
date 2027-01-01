import Image from "next/image"
import { redirect } from "next/navigation"
import {
  ArrowUpRight,
  ArrowRight,
  ArrowDown,
  Plus,
  Compass,
  Layers,
  SlidersHorizontal,
  ChartNoAxesCombined,
} from "lucide-react"
import { Mark } from "@/lib/mark"
import { ThemeSwitch } from "@/lib/theme"
import { Pulse } from "./pulse"
import "./landing.css"

const tools = [
  [
    "explorer",
    "Country Explorer",
    "How fast is the economy growing?",
    "Follow output, jobs and prices over time, down to the original release.",
    Compass,
  ],
  [
    "inflation",
    "Inflation Lab",
    "What’s getting more expensive?",
    "Compare changes in food and other prices with the overall cost of living.",
    Layers,
  ],
  [
    "forecasts",
    "Forecasts",
    "What might come next?",
    "See the range of possible outcomes and how often past estimates missed.",
    ChartNoAxesCombined,
  ],
  [
    "scenarios",
    "Scenario Studio",
    "What if conditions change?",
    "Change one assumption and compare two possible paths for US growth.",
    SlidersHorizontal,
  ],
] as const
const notes = [
  [
    "Where do the numbers come from?",
    "Meridian draws on official releases from sources including the US Bureau of Labor Statistics, India’s Ministry of Statistics and Programme Implementation, the Reserve Bank of India, the World Bank and the IMF. Each research view names its sources.",
  ],
  [
    "How recent are the readings?",
    "The dashboard uses a saved, verified dataset. Each indicator shows its own reporting period. A new GDP figure can arrive months after a price update. The Data Observatory shows the last check and any gaps.",
  ],
  [
    "Can I compare the two economies directly?",
    "Check the dates and definitions first. India’s financial year starts in April, while the US GDP series follows calendar quarters. Compare keeps incompatible periods separate.",
  ],
  [
    "How should I read a forecast?",
    "A forecast is an estimate with uncertainty. Check how the model did against simple alternatives in Model Lab. Some estimates are withheld when the evidence is too thin.",
  ],
]
export default async function Home({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>
}) {
  const query = await searchParams
  // Preserve previously bookmarked terminal links.
  if (typeof query.view === "string") {
    const params = new URLSearchParams()
    for (const key of ["view", "country", "id"]) {
      const value = query[key]
      if (typeof value === "string") params.set(key, value)
    }
    redirect("/dashboard?" + params)
  }
  return (
    <div className="landing" id="top">
      <a className="skip" href="#intro">
        Skip to introduction
      </a>
      <header className="mast wrap">
        <a className="wordmark" href="#top">
          <Mark />
          MERIDIAN
        </a>
        <nav aria-label="Landing page">
          <a href="#research">Research tools</a>
          <a href="#economies">Economies</a>
          <a href="#methods">Methodology</a>
        </nav>
        <div className="mast-actions">
          <ThemeSwitch />
          <a className="enter" href="/dashboard">
            Dashboard <ArrowUpRight />
          </a>
        </div>
      </header>
      <main>
        <div className="intro wrap" id="intro">
          <div className="intro-copy">
            <div className="overline">
              <i />
              Quantitative economic intelligence
            </div>
            <h1>
              The economy,
              <br />
              <em>
                in focus<span>.</span>
              </em>
            </h1>
            <p>
              Track growth and inflation in the US and India. Explore the data behind each shift and see what
              could come next.
            </p>
            <div className="hero-links">
              <a className="enter" href="/dashboard">
                Open dashboard <ArrowRight />
              </a>
              <a className="explore-link" href="#research">
                Explore tools <ArrowDown />
              </a>
            </div>
          </div>
          <div className="atlas">
            <Image
              className="engraving"
              src="/atlas.webp"
              alt=""
              width={1536}
              height={1024}
              preload
              unoptimized
            />
          </div>
        </div>
        <Pulse />
        <section id="research" className="landing-block wrap">
          <div className="overline">
            <i />
            Research tools
          </div>
          <h2>
            Start with a <em>question.</em>
          </h2>
          <div className="tool-grid">
            {tools.map(([key, name, question, body, Icon]) => (
              <a key={key} href={"/dashboard?view=" + key}>
                <div>
                  <Icon />
                  <span>{name}</span>
                  <ArrowUpRight />
                </div>
                <h3>{question}</h3>
                <p>{body}</p>
              </a>
            ))}
          </div>
        </section>
        <section id="economies" className="landing-block wrap">
          <div className="overline">
            <i />
            Economies
          </div>
          <h2>
            Two economies, <em>side by side.</em>
          </h2>
          <div className="city-grid">
            {(["USA", "IND"] as const).map((code) => (
              <a href={"/dashboard?view=overview&country=" + code} key={code}>
                <div className="city">
                  <Image
                    className="engraving"
                    src="/ports.webp"
                    alt=""
                    width={1536}
                    height={1024}
                    unoptimized
                  />
                </div>
                <h3>
                  {code === "USA" ? "United States" : "India"} <ArrowUpRight />
                </h3>
                <p>
                  {code === "USA"
                    ? "Output, jobs, consumer prices and interest rates"
                    : "Output, industrial production, consumer prices and the repo rate"}
                </p>
              </a>
            ))}
          </div>
          <a className="explore-link" href="/dashboard?view=compare">
            Compare annual indicators <ArrowRight />
          </a>
        </section>
        <section id="methods" className="landing-block wrap">
          <div>
            <div className="overline">
              <i />
              Methodology
            </div>
            <h2>
              Behind the <em>numbers.</em>
            </h2>
            <a className="explore-link" href="/dashboard?view=observatory">
              Visit Data Observatory <ArrowUpRight />
            </a>
          </div>
          <div>
            {notes.map(([question, body]) => (
              <details key={question}>
                <summary>
                  {question}
                  <Plus />
                </summary>
                <p>{body}</p>
              </details>
            ))}
          </div>
        </section>
      </main>
      <div className="landing-end wrap" role="contentinfo">
        <a className="wordmark" href="#top">
          <Mark />
          MERIDIAN
        </a>
        <a className="enter" href="/dashboard">
          Open dashboard <ArrowRight />
        </a>
      </div>
    </div>
  )
}
