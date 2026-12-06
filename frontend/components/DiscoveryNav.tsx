import Link from "next/link";

/** Documentation keeps its own routes after the research feature replaces Discovery. */
export function DiscoveryNav() {
  return <nav className="discovery-navigation" aria-label="Research and documentation">
    <Link href="/discovery">Discovery</Link>
    <Link href="/docs/data">Data &amp; methodology</Link>
    <Link href="/docs/api">API reference</Link>
  </nav>;
}
