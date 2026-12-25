import { NotificationCenter } from '../features/notifications/NotificationFeed';
import { localDemo } from './localDemo';
import { LiveDirections, LiveSources, LiveAdd, Unsupported } from '../pages/LivePages';
import { PositionHistory } from '../features/watchlist/PositionHistory';
import { CoveragePage } from '../pages/CoveragePage';
import { ExamMatchPage } from '../features/matching/ExamMatchPage';
import { CompetitionPage, CompetitionsIndex, CompetitorsPage } from '../pages/CompetitionPages';
import { LiveProfilePage, LiveSettingsPage } from '../pages/ProfilePages';
import {
  AddWatch, Dashboard, CompetitionList, Competitors, ForecastForm, ForecastMethod,
  ForecastResult, StatusPage, Watchlist,
} from '../pages/AppPages';
import { Action, EmptyMessage } from '../shared/UI';
import { decodeRouteId } from './navigation';
import { NotFound } from './NotFound';
import { FavoritesPage } from '../features/favorites/FavoritesPage';
import { ComparisonPage } from '../features/favorites/ComparisonPage';
import { RequireAccount } from './RequireAccount';
import { HowItWorks } from '../features/public/HowItWorks';

export function PrivateRoute({ path, search, tracked, onToggle }: {
  path: string;
  search: string;
  tracked: string[];
  onToggle: (id: string) => void;
}) {
  if (/^\/app\/competitions\/[^/]+$/.test(path)) {
    const id = decodeRouteId(path.split('/').at(-1)!);
    if (!id) return <NotFound />;
    return id === 'mtuci-se' && new URLSearchParams(location.search).get('mode') === 'demo' ? <Unsupported><CompetitionList /></Unsupported> : <CompetitionPage key={path} id={id} />;
  }
  if (/^\/app\/watchlist\/[^/]+$/.test(path) && path !== '/app/watchlist/add') {
    const id = decodeRouteId(path.split('/').at(-1)!);
    return id ? <LiveDirections key={path} id={id} /> : <NotFound />;
  }
  if (/^\/app\/competitions\/[^/]+\/competitors$/.test(path)) {
    const id = decodeRouteId(path.split('/').at(-2)!);
    if (!id) return <NotFound />;
    const demo = id === 'mtuci-se' && new URLSearchParams(location.search).get('mode') === 'demo';
    return demo ? <Unsupported><Competitors /></Unsupported> : <CompetitorsPage key={path} id={id} />;
  }
  switch (path) {
    case '/app': return new URLSearchParams(location.search).get('mode')==='demo' ? <Unsupported><Dashboard tracked={tracked}/></Unsupported> : <LiveDirections />;
    case '/app/competitions': return <CompetitionsIndex />;
    case '/app/profile': return <RequireAccount path={path}><LiveProfilePage /></RequireAccount>;
    case '/app/forecast': return new URLSearchParams(location.search).get('mode') === 'demo' ? <Unsupported><ForecastForm /></Unsupported> : <ExamMatchPage />;
    case '/app/forecast/example': return <Unsupported unavailable="Прогноз поступления пока недоступен. Для него нужна проверенная модель."><ForecastResult /></Unsupported>;
    case '/app/forecast/method': return new URLSearchParams(location.search).get('mode') === 'demo'
      ? <Unsupported><ForecastMethod /></Unsupported> : <HowItWorks />;
    case '/app/watchlist': return new URLSearchParams(location.search).get('mode')==='demo' ? <Unsupported><Watchlist tracked={tracked} onToggle={onToggle} /></Unsupported> : <LiveDirections />;
    case '/app/watchlist/add': return new URLSearchParams(location.search).get('mode')==='demo' ? <Unsupported><AddWatch tracked={tracked} onToggle={onToggle} /></Unsupported> : <LiveAdd />;
    case '/app/favorites': return <FavoritesPage />;
    case '/app/compare': return <ComparisonPage search={search} />;
    case '/app/history': return <PositionHistory />;
    case '/app/notifications': return localDemo ? <NotFound /> : <NotificationCenter search={search} />;
    case '/app/settings': return <RequireAccount path={path}><LiveSettingsPage /></RequireAccount>;
    case '/app/sources': return <LiveSources />;
    case '/app/coverage': return <CoveragePage />;
    case '/app/states/empty': return <Unsupported><StatusPage variant="empty" /></Unsupported>;
    case '/app/states/error': return <Unsupported><StatusPage variant="error" /></Unsupported>;
    case '/app/states/success': return <Unsupported><StatusPage variant="success" /></Unsupported>;
    default: return <EmptyMessage title="Страница не найдена" description="Маршрут не предусмотрен прототипом." action={<Action to="/app">На главную ↗</Action>} />;
  }
}
