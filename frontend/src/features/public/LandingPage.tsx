import { Header } from '../../components/Header';
import { Hero } from '../../components/Hero';
import { StatsStrip } from '../../components/StatsStrip';
import { Problems } from '../../components/Problems';
import { Features } from '../../components/Features';
import { Calculator } from '../../components/Calculator';
import { Competition } from '../../components/Competition';
import { Testimonial } from '../../components/Testimonial';
import { FAQ } from '../../components/FAQ';
import { FinalCTA } from '../../components/FinalCTA';
import { LiveLanding } from './LiveLanding';

export function LandingPage({ demo }: { demo: boolean }) {
  return (
    <div className="landing-page">
      <Header demo={demo} />
      {demo ? <main>
        <aside className="container" aria-label="Демонстрационный режим">
          <strong>Демонстрация интерфейса.</strong> Примеры баллов, списков и прогнозов не поступают с сервера.
          <p><a href="/">В рабочий режим ↗</a></p>
        </aside>
        <Hero />
        <StatsStrip />
        <Problems />
        <Features />
        <Calculator />
        <Competition />
        <Testimonial />
        <FAQ />
        <FinalCTA />
      </main> : <LiveLanding />}
    </div>
  );
}
