import Link from "next/link";

export default function Home() {
  return (
    <main className="welcome-page">
      <div className="welcome-orb orb-one" />
      <div className="welcome-orb orb-two" />
      <nav className="welcome-nav"><div className="brand"><span className="brand-mark">f</span><span>forecast<span>OS</span></span></div><Link href="/dashboard">Open workspace →</Link></nav>
      <section className="welcome-hero">
        <p className="eyebrow">DECISION INTELLIGENCE FOR MODERN AGENCIES</p>
        <h1>See the next move<br />before it becomes obvious.</h1>
        <p>ForecastOS turns performance signals into a clear revenue outlook, budget decision, and executive-ready narrative.</p>
        <div className="welcome-actions"><Link className="welcome-primary" href="/dashboard">Enter ForecastOS <span>→</span></Link><a className="welcome-secondary" href="#foundation">Phase 1 foundation</a></div>
      </section>
      <section className="welcome-proof" id="foundation"><div><span>9</span><small>Connected product routes</small></div><div><span>3</span><small>Live local scenarios</small></div><div><span>1</span><small>Shared decision workspace</small></div></section>
    </main>
  );
}
