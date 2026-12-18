"""Bounded programme batch tests with fake transport and native publication."""
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import time

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.program_catalog_batch import capture_batch, publish_batch, robots_delay
from app.program_catalog_batch_fetch import bounded_fetch
from app.program_catalog_models import ProgramCatalogPublication, ProgramCatalogRevision
from app.program_catalog_sources import ProgrammeSource, select_sources
from app.sources.fetcher import FetchError, FetchPolicy, FetchResult
from app.sources.storage import RawStore
from native_support import postgres_engine  # noqa: F401
from test_program_catalog_import import source


ROBOTS = b'User-agent: *\nDisallow:\nCrawl-delay: 2\n'
FIRST = ProgrammeSource('first', 'miccedu-1766', 2027, 'https://example.org/first')
SECOND = ProgrammeSource('second', 'miccedu-1507', 2027, 'https://other.example.org/second')


class Clock:
    now = 1_800_000_000

    def time(self):
        return self.now

    def pause(self, delay):
        self.now += delay


def response(url, body):
    mime = 'text/plain' if url.endswith('/robots.txt') else 'text/html'
    return FetchResult(url, body, mime, hashlib.sha256(body).hexdigest(), datetime.now(timezone.utc), 'utf-8')


def test_registry_separates_campaigns_and_rejects_unknown_keys():
    assert {s.key for s in select_sources(2027)} == {
        'hse-design-2027', 'hse-urban-planning-2027', 'nntu-metallurgy-2027',
        'itmo-announcements-2027', 'rudn-admission-2027', 'sfu-admission-2027'}
    assert [s.key for s in select_sources(2026)] == [
        'adyg-bachelor-extramural-places-2026',
        'adyg-bachelor-full-time-places-2026',
        'adyg-bachelor-part-time-places-2026',
        'adyg-specialist-full-time-places-2026',
        'agatu-bachelor-extramural-places-2026',
        'agatu-bachelor-full-time-places-2026',
        'agatu-specialist-full-time-places-2026',
        'agiki-bachelor-extramural-places-2026',
        'agiki-bachelor-full-time-places-2026',
        'agiki-specialist-full-time-places-2026',
        'almet-bachelor-full-time-places-2026',
        'altstu-bachelor-extramural-places-2026',
        'altstu-bachelor-full-time-places-2026',
        'altstu-bachelor-part-time-places-2026',
        'altstu-specialist-extramural-places-2026',
        'altstu-specialist-full-time-places-2026',
        'amurgma-specialist-full-time-places-2026',
        'asau-bachelor-extramural-places-2026',
        'asau-bachelor-full-time-places-2026',
        'asau-specialist-extramural-places-2026',
        'asau-specialist-full-time-places-2026',
        'astgmu-specialist-full-time-places-2026',
        'asu-bachelor-extramural-2026',
        'asu-bachelor-full-time-2026',
        'asu-bachelor-part-time-2026',
        'asu-specialist-extramural-2026',
        'asu-specialist-full-time-2026',
        'bashgmu-bachelor-full-time-places-2026',
        'bashgmu-bachelor-part-time-places-2026',
        'bashgmu-specialist-full-time-places-2026',
        'batip-bachelor-extramural-places-2026',
        'batip-bachelor-full-time-places-2026',
        'batip-bachelor-part-time-places-2026',
        'belgau-bachelor-extramural-places-2026',
        'belgau-bachelor-full-time-places-2026',
        'belgau-bachelor-part-time-places-2026',
        'belgau-specialist-extramural-places-2026',
        'belgau-specialist-full-time-places-2026',
        'bgpu-bachelor-extramural-places-2026',
        'bgpu-bachelor-full-time-places-2026',
        'bgu-bachelor-extramural-places-2026',
        'bgu-bachelor-full-time-places-2026',
        'bgu-bachelor-part-time-places-2026',
        'bgu-specialist-extramural-places-2026',
        'bgu-specialist-full-time-places-2026',
        'bmstu-01-03-02-bachelor-2026',
        'bmstu-01-03-03-bachelor-2026',
        'bmstu-01-03-04-bachelor-2026',
        'bmstu-02-03-01-bachelor-2026',
        'bmstu-09-03-01-bachelor-2026',
        'bmstu-09-03-02-bachelor-2026',
        'bmstu-09-03-03-bachelor-2026',
        'bmstu-09-03-04-bachelor-2026',
        'bmstu-10-05-01-specialist-2026',
        'bmstu-10-05-03-specialist-2026',
        'bmstu-10-05-05-specialist-2026',
        'bmstu-11-03-03-bachelor-2026',
        'bmstu-11-03-04-bachelor-2026',
        'bmstu-11-05-01-specialist-2026',
        'bmstu-12-03-04-bachelor-2026',
        'bmstu-12-03-05-bachelor-2026',
        'bmstu-12-05-01-specialist-2026',
        'bmstu-13-03-02-bachelor-2026',
        'bmstu-13-03-03-bachelor-2026',
        'bmstu-14-05-01-specialist-2026',
        'bmstu-15-03-01-bachelor-2026',
        'bmstu-15-03-02-bachelor-2026',
        'bmstu-15-03-03-bachelor-2026',
        'bmstu-15-03-04-bachelor-2026',
        'bmstu-15-03-06-bachelor-2026',
        'bmstu-15-05-01-specialist-2026',
        'bmstu-15-05-02-specialist-2026',
        'bmstu-16-03-01-bachelor-2026',
        'bmstu-16-03-02-bachelor-2026',
        'bmstu-16-03-03-bachelor-2026',
        'bmstu-16-05-01-specialist-2026',
        'bmstu-17-05-01-specialist-2026',
        'bmstu-17-05-02-specialist-2026',
        'bmstu-20-03-01-bachelor-2026',
        'bmstu-22-03-01-bachelor-2026',
        'bmstu-23-05-01-specialist-2026',
        'bmstu-23-05-02-specialist-2026',
        'bmstu-24-03-01-bachelor-2026',
        'bmstu-24-05-01-specialist-2026',
        'bmstu-24-05-02-specialist-2026',
        'bmstu-24-05-04-specialist-2026',
        'bmstu-24-05-06-specialist-2026',
        'bmstu-27-03-01-bachelor-2026',
        'bmstu-27-03-04-bachelor-2026',
        'bmstu-27-03-05-bachelor-2026',
        'bmstu-28-03-02-bachelor-2026',
        'bmstu-38-03-01-bachelor-2026',
        'bmstu-38-03-02-bachelor-2026',
        'bmstu-38-03-05-bachelor-2026',
        'bmstu-45-03-02-bachelor-2026',
        'bmstu-45-03-03-bachelor-2026',
        'bmstu-54-03-01-bachelor-2026',
        'brstu-bachelor-extramural-places-2026',
        'brstu-bachelor-full-time-places-2026',
        'brstu-bachelor-part-time-places-2026',
        'brstu-specialist-extramural-places-2026',
        'brstu-specialist-full-time-places-2026',
        'bryanskstu-bachelor-extramural-places-2026',
        'bryanskstu-bachelor-full-time-places-2026',
        'bryanskstu-bachelor-part-time-places-2026',
        'bryanskstu-specialist-extramural-places-2026',
        'bryanskstu-specialist-full-time-places-2026',
        'bspu-akmulla-bachelor-extramural-places-2026',
        'bspu-akmulla-bachelor-full-time-places-2026',
        'bspu-akmulla-bachelor-part-time-places-2026',
        'bspu-akmulla-specialist-full-time-places-2026',
        'bstu-shukhov-bachelor-extramural-places-2026',
        'bstu-shukhov-bachelor-full-time-places-2026',
        'bstu-shukhov-bachelor-part-time-places-2026',
        'bsu-bachelor-extramural-plan-2026',
        'bsu-bachelor-full-time-plan-2026',
        'bsu-bachelor-kcp-2026',
        'bsu-bachelor-part-time-plan-2026',
        'bsu-specialist-full-time-plan-2026',
        'bsu-specialist-kcp-2026',
        'cfuv-bachelor-extramural-places-2026',
        'cfuv-bachelor-full-time-places-2026',
        'cfuv-specialist-full-time-places-2026',
        'csu-bachelor-extramural-plan-2026',
        'csu-bachelor-full-time-plan-2026',
        'csu-bachelor-part-time-plan-2026',
        'csu-specialist-extramural-plan-2026',
        'csu-specialist-full-time-plan-2026',
        'dgi-bachelor-extramural-places-2026',
        'dgi-bachelor-full-time-places-2026',
        'dgmu-specialist-full-time-places-2026',
        'dgu-bachelor-full-time-places-2026',
        'dgu-specialist-full-time-places-2026',
        'donntu-bachelor-full-time-places-2026',
        'donntu-specialist-full-time-places-2026',
        'gatchina-bachelor-extramural-places-2026',
        'gatchina-bachelor-full-time-places-2026',
        'gatchina-bachelor-part-time-places-2026',
        'ggtu-bachelor-extramural-places-2026',
        'ggtu-bachelor-full-time-places-2026',
        'ggtu-bachelor-part-time-places-2026',
        'gikit-bachelor-places-2026',
        'gikit-specialist-places-2026',
        'gitis-bachelor-places-2026',
        'gitis-specialist-places-2026',
        'gorski-bachelor-extramural-places-2026',
        'gorski-bachelor-full-time-places-2026',
        'gorski-specialist-extramural-places-2026',
        'gorski-specialist-full-time-places-2026',
        'gstou-bachelor-places-2026',
        'gstou-specialist-places-2026',
        'guap-bachelor-places-2026',
        'guap-specialist-places-2026',
        'gumrf-bachelor-extramural-places-2026',
        'gumrf-bachelor-full-time-places-2026',
        'gumrf-bachelor-part-time-places-2026',
        'gumrf-specialist-extramural-places-2026',
        'gumrf-specialist-full-time-places-2026',
        'guu-bachelor-places-2026',
        'herzen-bachelor-extramural-places-2026',
        'herzen-bachelor-full-time-places-2026',
        'herzen-specialist-full-time-places-2026',
        'hse-bachelor-seats-2026',
        'hse-specialist-seats-2026',
        'ibispb-bachelor-extramural-places-2026',
        'ibispb-bachelor-full-time-places-2026',
        'ibispb-bachelor-part-time-places-2026',
        'ibispb-specialist-extramural-places-2026',
        'ibispb-specialist-full-time-places-2026',
        'ispu-bachelor-extramural-places-2026',
        'ispu-bachelor-full-time-places-2026',
        'ispu-specialist-full-time-places-2026',
        'isu-bachelor-places-2026',
        'isu-specialist-places-2026',
        'isuct-bachelor-full-time-plan-2026',
        'itmo-ai-2026',
        'itmo-aiengineer-2026',
        'itmo-bioengineering-2026',
        'itmo-chemengineering-2026',
        'itmo-cloud-2026',
        'itmo-computer-systems-2026',
        'itmo-design-2026',
        'itmo-devops-2026',
        'itmo-ecotechnology-2026',
        'itmo-gamedev-2026',
        'itmo-infochemistry-2026',
        'itmo-information-security-2026',
        'itmo-laser-2026',
        'itmo-neurotechnologies-2026',
        'itmo-programming-2026',
        'itmo-robotics-ai-2026',
        'itmo-software-engineering-2026',
        'itmo-theoretical-physics-2026',
        'itmo-urbanistics-2026',
        'itmo-wireless-2026',
        'ivgu-bachelor-full-time-kcp-2026',
        'ivgu-bachelor-part-time-kcp-2026',
        'ivgu-specialist-full-time-kcp-2026',
        'kalmgu-bachelor-extramural-plan-2026',
        'kalmgu-bachelor-full-time-plan-2026',
        'kalmgu-specialist-extramural-plan-2026',
        'kalmgu-specialist-full-time-plan-2026',
        'kant-bachelor-full-time-places-2026',
        'kant-specialist-full-time-places-2026',
        'kbsu-bachelor-extramural-places-2026',
        'kbsu-bachelor-full-time-places-2026',
        'kbsu-bachelor-part-time-places-2026',
        'kbsu-specialist-extramural-places-2026',
        'kbsu-specialist-full-time-places-2026',
        'kemsu-bachelor-places-2026',
        'kemsu-specialist-places-2026',
        'kgasu-bachelor-extramural-kcp-2026',
        'kgasu-bachelor-full-time-kcp-2026',
        'kgasu-bachelor-part-time-kcp-2026',
        'kgasu-specialist-full-time-kcp-2026',
        'kgsu-bachelor-extramural-plan-2026',
        'kgsu-bachelor-full-time-plan-2026',
        'kgsu-bachelor-part-time-plan-2026',
        'kgsu-specialist-extramural-plan-2026',
        'kgsu-specialist-full-time-plan-2026',
        'khakassia-bachelor-plan-2026',
        'kirovgma-bachelor-extramural-places-2026',
        'kirovgma-specialist-full-time-places-2026',
        'kostroma-bachelor-extramural-plan-2026',
        'kostroma-bachelor-full-time-plan-2026',
        'kostroma-bachelor-part-time-plan-2026',
        'kostroma-specialist-extramural-plan-2026',
        'kostroma-specialist-full-time-plan-2026',
        'kpfu-bachelor-extramural-places-2026',
        'kpfu-bachelor-full-time-places-2026',
        'kpfu-bachelor-part-time-places-2026',
        'kpfu-specialist-full-time-places-2026',
        'kubsau-bachelor-extramural-places-2026',
        'kubsau-bachelor-full-time-places-2026',
        'kubsau-bachelor-part-time-places-2026',
        'kubsau-specialist-extramural-places-2026',
        'kubsau-specialist-full-time-places-2026',
        'kubsau-specialist-part-time-places-2026',
        'kubstu-bachelor-extramural-plan-2026',
        'kubstu-bachelor-full-time-plan-2026',
        'kubstu-bachelor-part-time-plan-2026',
        'kubstu-specialist-extramural-plan-2026',
        'kubstu-specialist-full-time-plan-2026',
        'kubsu-bachelor-extramural-places-2026',
        'kubsu-bachelor-full-time-places-2026',
        'kubsu-bachelor-part-time-places-2026',
        'kubsu-specialist-extramural-places-2026',
        'kubsu-specialist-full-time-places-2026',
        'kursk-bachelor-plan-2026',
        'kursk-specialist-plan-2026',
        'kurskmed-bachelor-full-time-places-2026',
        'kurskmed-specialist-full-time-places-2026',
        'kuzstu-bachelor-extramural-places-2026',
        'kuzstu-bachelor-full-time-places-2026',
        'kuzstu-bachelor-part-time-places-2026',
        'kuzstu-specialist-extramural-places-2026',
        'kuzstu-specialist-full-time-places-2026',
        'kuzstu-specialist-part-time-places-2026',
        'leti-bachelor-places-2026',
        'leti-specialist-places-2026',
        'lgpu-bachelor-full-time-places-2026',
        'lgpu-bachelor-part-time-places-2026',
        'lgpu-specialist-full-time-places-2026',
        'lgtu-bachelor-extramural-kcp-2026',
        'lgtu-bachelor-full-time-kcp-2026',
        'lgtu-bachelor-part-time-kcp-2026',
        'lgtu-specialist-full-time-kcp-2026',
        'madi-bachelor-places-2026',
        'madi-specialist-places-2026',
        'magtu-bachelor-places-2026',
        'magtu-specialist-places-2026',
        'marhi-bachelor-plan-2026',
        'mari-bachelor-places-2026',
        'mari-specialist-places-2026',
        'mephi-bachelor-places-2026',
        'mephi-specialist-places-2026',
        'mglu-bachelor-places-2026',
        'mglu-specialist-places-2026',
        'mgppu-bachelor-places-2026',
        'mgppu-specialist-places-2026',
        'mgsu-bachelor-plan-2026',
        'mgsu-specialist-plan-2026',
        'mgtu-ga-bachelor-plan-2026',
        'mgtu-ga-specialist-plan-2026',
        'miet-bachelor-plan-2026',
        'miit-bachelor-places-2026',
        'miit-specialist-places-2026',
        'minin-bachelor-extramural-places-2026',
        'minin-bachelor-full-time-places-2026',
        'minin-bachelor-part-time-places-2026',
        'minin-specialist-full-time-places-2026',
        'mirea-fulltime-bachelor-2026',
        'mirea-fulltime-specialist-2026',
        'mirea-parttime-bachelor-2026',
        'molochnoe-bachelor-extramural-places-2026',
        'molochnoe-bachelor-full-time-places-2026',
        'molochnoe-specialist-full-time-places-2026',
        'molochnoe-specialist-part-time-places-2026',
        'mordgpi-bachelor-full-time-places-2026',
        'mosconsv-specialist-places-2026',
        'mspi-bachelor-extramural-paid-2026',
        'mspi-bachelor-full-time-kcp-2026',
        'mspi-bachelor-full-time-paid-2026',
        'mspi-bachelor-part-time-paid-2026',
        'msu-bachelor-plan-2026',
        'msu-specialist-plan-2026',
        'mtuci-01-03-02-1-2026',
        'mtuci-02-03-01-2-2026',
        'mtuci-09-03-01-3-2026',
        'mtuci-09-03-01-4-2026',
        'mtuci-09-03-02-5-2026',
        'mtuci-09-03-03-6-2026',
        'mtuci-09-03-04-7-2026',
        'mtuci-10-03-01-8-2026',
        'mtuci-10-03-01-9-2026',
        'mtuci-10-05-02-10-2026',
        'mtuci-11-03-01-11-2026',
        'mtuci-11-03-02-12-2026',
        'mtuci-11-03-02-13-2026',
        'mtuci-15-03-04-14-2026',
        'mtuci-27-03-04-15-2026',
        'mtuci-38-03-01-16-2026',
        'mtuci-38-03-05-17-2026',
        'mtuci-42-03-01-18-2026',
        'muctr-bachelor-places-2026',
        'muctr-specialist-places-2026',
        'narfu-bachelor-places-2026',
        'narfu-specialist-places-2026',
        'ncfu-bachelor-full-time-budget-2026',
        'ncsa-bachelor-extramural-places-2026',
        'ncsa-bachelor-full-time-places-2026',
        'ncsa-bachelor-part-time-places-2026',
        'ncsa-specialist-extramural-places-2026',
        'ncsa-specialist-full-time-places-2026',
        'ncsa-specialist-part-time-places-2026',
        'nnovcons-bachelor-full-time-places-2026',
        'nnovcons-specialist-full-time-places-2026',
        'nntu-bachelor-places-2026',
        'nntu-specialist-places-2026',
        'nosu-bachelor-extramural-places-2026',
        'nosu-bachelor-full-time-places-2026',
        'nosu-bachelor-part-time-places-2026',
        'nosu-specialist-full-time-places-2026',
        'novgu-bachelor-extramural-plan-2026',
        'novgu-bachelor-full-time-plan-2026',
        'novgu-bachelor-part-time-plan-2026',
        'novgu-specialist-full-time-plan-2026',
        'nstu-bachelor-extramural-plan-2026',
        'nstu-bachelor-full-time-plan-2026',
        'nstu-bachelor-part-time-plan-2026',
        'nstu-specialist-full-time-plan-2026',
        'nstu-specialist-part-time-plan-2026',
        'nsu-bachelor-places-2026',
        'nsu-specialist-places-2026',
        'omgpu-bachelor-extramural-places-2026',
        'omgpu-bachelor-full-time-places-2026',
        'orel-bachelor-extramural-plan-2026',
        'orel-bachelor-full-time-plan-2026',
        'orel-bachelor-part-time-plan-2026',
        'orel-specialist-extramural-plan-2026',
        'orel-specialist-full-time-plan-2026',
        'penzgtu-bachelor-extramural-kcp-2026',
        'penzgtu-bachelor-full-time-kcp-2026',
        'penzgtu-bachelor-part-time-kcp-2026',
        'penzgtu-specialist-full-time-kcp-2026',
        'petrsu-bachelor-extramural-kcp-2026',
        'petrsu-bachelor-full-time-kcp-2026',
        'petrsu-bachelor-part-time-kcp-2026',
        'petrsu-specialist-extramural-kcp-2026',
        'petrsu-specialist-full-time-kcp-2026',
        'pguas-bachelor-extramural-plan-2026',
        'pguas-bachelor-full-time-plan-2026',
        'pguas-bachelor-part-time-plan-2026',
        'pguas-specialist-extramural-plan-2026',
        'pguas-specialist-full-time-plan-2026',
        'psu-bachelor-extramural-kcp-2026',
        'psu-bachelor-full-time-kcp-2026',
        'psu-specialist-extramural-kcp-2026',
        'psu-specialist-full-time-kcp-2026',
        'raikin-bachelor-full-time-places-2026',
        'raikin-specialist-full-time-places-2026',
        'ranepa-bachelor-extramural-places-2026',
        'ranepa-bachelor-full-time-places-2026',
        'ranepa-bachelor-part-time-places-2026',
        'ranepa-specialist-extramural-places-2026',
        'ranepa-specialist-full-time-places-2026',
        'ranepa-specialist-part-time-places-2026',
        'rea-bachelor-full-time-places-2026',
        'rea-bachelor-part-time-places-2026',
        'rea-specialist-full-time-places-2026',
        'rea-specialist-part-time-places-2026',
        'rghpu-bachelor-places-2026',
        'rghpu-specialist-places-2026',
        'rgisi-bachelor-extramural-places-2026',
        'rgisi-bachelor-full-time-places-2026',
        'rgisi-specialist-extramural-places-2026',
        'rgisi-specialist-full-time-places-2026',
        'rosunimed-bachelor-plan-2026',
        'rosunimed-specialist-plan-2026',
        'rudn-bachelor-directions-2026',
        'rudn-specialist-directions-2026',
        'samgtu-bachelor-extramural-kcp-2026',
        'samgtu-bachelor-full-time-kcp-2026',
        'samgtu-bachelor-part-time-kcp-2026',
        'samgtu-specialist-extramural-kcp-2026',
        'samgtu-specialist-full-time-kcp-2026',
        'samgtu-specialist-part-time-kcp-2026',
        'sarcons-bachelor-full-time-places-2026',
        'sarcons-specialist-full-time-places-2026',
        'sfedu-bachelor-extramural-plan-2026',
        'sfedu-bachelor-full-time-plan-2026',
        'sfedu-specialist-full-time-plan-2026',
        'sfu-bachelor-guide-2026',
        'sfu-specialist-guide-2026',
        'sgu-seats-2026',
        'siblu-bachelor-extramural-places-2026',
        'siblu-bachelor-full-time-places-2026',
        'siblu-specialist-full-time-places-2026',
        'smtu-bachelor-places-2026',
        'smtu-specialist-places-2026',
        'spbftu-bachelor-places-2026',
        'spbgu-bachelor-programs-2026',
        'spbgu-specialist-programs-2026',
        'spbguga-bachelor-places-2026',
        'spbguga-specialist-places-2026',
        'spbguvm-bachelor-places-2026',
        'spbguvm-specialist-places-2026',
        'spbiem-bachelor-extramural-places-2026',
        'spbiem-bachelor-full-time-places-2026',
        'spbiem-bachelor-part-time-places-2026',
        'ssau-bachelor-extramural-places-2026',
        'ssau-bachelor-full-time-places-2026',
        'ssau-bachelor-part-time-places-2026',
        'ssau-specialist-full-time-places-2026',
        'sseu-bachelor-extramural-plan-2026',
        'sseu-bachelor-full-time-plan-2026',
        'sseu-bachelor-part-time-plan-2026',
        'sseu-specialist-full-time-plan-2026',
        'sseu-specialist-part-time-plan-2026',
        'surgu-bachelor-extramural-places-2026',
        'surgu-bachelor-full-time-places-2026',
        'surgu-bachelor-part-time-places-2026',
        'surgu-specialist-extramural-places-2026',
        'surgu-specialist-full-time-places-2026',
        'susu-bachelor-extramural-places-2026',
        'susu-bachelor-full-time-places-2026',
        'susu-bachelor-part-time-places-2026',
        'susu-specialist-extramural-places-2026',
        'susu-specialist-full-time-places-2026',
        'syktsu-bachelor-extramural-kcp-2026',
        'syktsu-bachelor-full-time-kcp-2026',
        'syktsu-specialist-full-time-kcp-2026',
        'timiryazev-bachelor-programs-2026',
        'timiryazev-specialist-programs-2026',
        'togu-bachelor-extramural-places-2026',
        'togu-bachelor-full-time-places-2026',
        'togu-bachelor-part-time-places-2026',
        'togu-specialist-extramural-places-2026',
        'togu-specialist-full-time-places-2026',
        'tpu-bachelor-extramural-places-2026',
        'tpu-bachelor-full-time-places-2026',
        'tpu-bachelor-part-time-places-2026',
        'tpu-specialist-extramural-places-2026',
        'tpu-specialist-full-time-places-2026',
        'tstu-bachelor-extramural-plan-2026',
        'tstu-bachelor-full-time-plan-2026',
        'tstu-bachelor-part-time-plan-2026',
        'tstu-specialist-extramural-plan-2026',
        'tstu-specialist-full-time-plan-2026',
        'tsu-bachelor-extramural-places-2026',
        'tsu-bachelor-full-time-places-2026',
        'tsu-specialist-extramural-places-2026',
        'tsu-specialist-full-time-places-2026',
        'tsutmb-bachelor-extramural-plan-2026',
        'tsutmb-bachelor-full-time-plan-2026',
        'tsutmb-bachelor-part-time-plan-2026',
        'tsutmb-specialist-extramural-plan-2026',
        'tsutmb-specialist-full-time-plan-2026',
        'tsutmb-specialist-part-time-plan-2026',
        'tversu-bachelor-extramural-plan-2026',
        'tversu-bachelor-full-time-plan-2026',
        'tversu-bachelor-part-time-plan-2026',
        'tversu-specialist-full-time-plan-2026',
        'udsu-bachelor-places-2026',
        'udsu-specialist-places-2026',
        'unecon-bachelor-places-2026',
        'unecon-specialist-places-2026',
        'usma-specialist-full-time-places-2026',
        'utmn-bachelor-bvo-2026',
        'utmn-specialist-bvo-2026',
        'uust-bachelor-places-2026',
        'uust-specialist-places-2026',
        'uvauga-bachelor-extramural-places-2026',
        'uvauga-bachelor-full-time-places-2026',
        'uvauga-specialist-extramural-places-2026',
        'uvauga-specialist-full-time-places-2026',
        'v-gau-bachelor-extramural-places-2026',
        'v-gau-bachelor-full-time-places-2026',
        'v-gau-bachelor-part-time-places-2026',
        'v-gau-specialist-full-time-places-2026',
        'v-gau-specialist-part-time-places-2026',
        'vgifk-bachelor-extramural-places-2026',
        'vgifk-bachelor-full-time-places-2026',
        'vgii-bachelor-extramural-places-2026',
        'vgii-bachelor-full-time-places-2026',
        'vgii-specialist-full-time-places-2026',
        'vgik-bachelor-places-2026',
        'vgik-specialist-places-2026',
        'vgsa-bachelor-extramural-places-2026',
        'vgsa-bachelor-full-time-places-2026',
        'vgsa-specialist-full-time-places-2026',
        'viepp-bachelor-extramural-places-2026',
        'viepp-bachelor-full-time-places-2026',
        'vlgafk-bachelor-extramural-places-2026',
        'vlgafk-bachelor-full-time-places-2026',
        'vlsu-bachelor-extramural-kcp-2026',
        'vlsu-bachelor-full-time-kcp-2026',
        'vlsu-bachelor-part-time-kcp-2026',
        'vlsu-specialist-extramural-kcp-2026',
        'vlsu-specialist-full-time-kcp-2026',
        'vlsu-specialist-part-time-kcp-2026',
        'vogu-bachelor-extramural-places-2026',
        'vogu-bachelor-full-time-places-2026',
        'vogu-bachelor-part-time-places-2026',
        'vogu-specialist-extramural-places-2026',
        'vogu-specialist-full-time-places-2026',
        'volgmed-bachelor-full-time-places-2026',
        'volgmed-specialist-full-time-places-2026',
        'volsu-bachelor-extramural-places-2026',
        'volsu-bachelor-full-time-places-2026',
        'volsu-bachelor-part-time-places-2026',
        'volsu-specialist-extramural-places-2026',
        'volsu-specialist-full-time-places-2026',
        'vsiep-bachelor-extramural-places-2026',
        'vsiep-bachelor-full-time-places-2026',
        'vsiep-bachelor-part-time-places-2026',
        'vstu-bachelor-places-2026',
        'vstu-specialist-places-2026',
        'vsu-bachelor-full-time-kcp-2026',
        'vsu-specialist-full-time-kcp-2026',
        'vyatka-bachelor-full-time-kcp-2026',
        'vyatka-specialist-full-time-kcp-2026',
        'yati-bachelor-extramural-places-2026',
        'yati-bachelor-full-time-places-2026',
        'yati-specialist-extramural-places-2026',
        'yati-specialist-full-time-places-2026',
        'ystu-bachelor-full-time-kcp-2026',
        'ystu-specialist-full-time-kcp-2026',
        'zabgu-bachelor-full-time-kcp-2026',
        'zabgu-specialist-full-time-kcp-2026']
    for keys in (['sgu-seats-2026'], ['hse-design-2027']*2, []):
        with pytest.raises(ValueError):
            select_sources(2027, keys)


@pytest.mark.parametrize('robots,error', [
    (b'User-agent: *\nAllow: /\nDisallow: /*?restricted=*', 'robots_disallowed'),
    (b'User-agent: AdmitFlow\nDisallow: /f%69rst$', 'robots_disallowed'),
    (b'User-agent: *\nCrawl-delay: 60.1', 'source_requires_longer_delay'),
    (b'User-agent: *\nRequest-rate: 1/120', 'source_requires_longer_delay'),
    (b'<html>\nUser-agent: *\n</html>', 'invalid_robots_document'),
])
def test_robots_blocks_unsafe_paths_or_unsupported_waits(robots, error):
    url = FIRST.url + '?restricted=true' if b'?' in robots else FIRST.url
    with pytest.raises(ValueError, match=error):
        robots_delay(robots, 'utf-8', url)


def test_robots_matches_anchored_paths_and_rounds_up_delay():
    robots = b'User-agent: *\nDisallow: /first$\nRequest-rate: 2/7\nCrawl-delay: 3.1'
    assert robots_delay(robots, 'utf-8', FIRST.url + '?visible=1') == 4


def test_batch_limit_resume_and_hash_revalidation(tmp_path):
    store = RawStore(tmp_path/'capture')
    clock = Clock()
    requests = []
    def fetch(url, **kw):
        requests.append((url, kw, clock.now))
        return response(url, ROBOTS if url.endswith('/robots.txt') else b'<p>candidate</p>')
    kwargs = dict(limit=1, fetch=fetch, pause=clock.pause, clock=clock.time)
    first = capture_batch([FIRST,SECOND], store, **kwargs)
    assert [r['status'] for r in first['items']] == ['captured','pending']
    assert first['items'][0]['publication'] == 'review_required'
    assert not first['allSourcesSucceeded']
    assert [(u, t) for u, _, t in requests] == [('https://example.org/robots.txt', clock.now-2), (FIRST.url, clock.now)]
    assert requests[0][1]['maximum'] == 256*1024 and requests[1][1]['maximum'] == 5*1024*1024
    last = capture_batch([FIRST,SECOND], store, **kwargs)
    assert last['allSourcesSucceeded'] and not last['completeUniversityCatalog']
    assert last['items'][0]['reused'] and last['attemptedSources'] == 1 and len(requests) == 4
    third = capture_batch([FIRST,SECOND], store, **kwargs)
    assert third['attemptedSources'] == 0 and len(requests) == 4
    (store.root/third['items'][0]['sha256']).write_bytes(b'corrupt')
    broken = capture_batch([FIRST,SECOND], store, **kwargs)
    assert broken['items'][0]['error'] == 'raw_hash_mismatch'
    assert not broken['allSourcesSucceeded'] and len(requests) == 4


def test_batch_limit_does_not_cap_total_registry_size(tmp_path):
    sources = [replace(FIRST, key=f'source-{i}', url=f'https://source-{i}.example.org/admission') for i in range(13)]
    store = RawStore(tmp_path/'capture')
    requests = []
    def fetch(url, **_):
        requests.append(url)
        return response(url, ROBOTS)
    first = capture_batch(sources, store, limit=10, pause=lambda _: None, fetch=fetch)
    assert first['attemptedSources'] == 10 and not first['allSourcesSucceeded']
    second = capture_batch(sources, store, limit=10, pause=lambda _: None, fetch=fetch)
    assert second['attemptedSources'] == 3 and second['allSourcesSucceeded']
    assert sum(item.get('reused', False) for item in second['items']) == 10
    assert len(requests) == len(set(requests)) == 26


def test_transient_failure_backs_off_by_host_and_keeps_other_sources_running(tmp_path):
    clock, store = Clock(), RawStore(tmp_path/'capture')
    same = replace(FIRST, key='same-host', url='https://example.org/other')
    requests = []
    def fetch(url, **_):
        requests.append(url)
        if url == FIRST.url:
            raise FetchError('rate_limited', retry_after=120)
        return response(url, ROBOTS if url.endswith('/robots.txt') else b'<p>other</p>')
    kwargs = dict(fetch=fetch, pause=clock.pause, clock=clock.time)
    first = capture_batch([FIRST,same,SECOND], store, **kwargs)
    assert [r['status'] for r in first['items']] == ['deferred','deferred','captured']
    assert first['items'][0]['notBefore'] == first['items'][1]['notBefore'] >= clock.now+118
    assert same.url not in requests
    assert capture_batch([FIRST], store, **kwargs)['attemptedSources'] == 0
    for _ in range(2):
        clock.pause(130)
        last = capture_batch([FIRST], store, **kwargs)
    assert last['items'][0]['status'] == 'blocked' and last['items'][0]['attempts'] == 3
    clock.pause(500)
    assert capture_batch([FIRST], store, **kwargs)['attemptedSources'] == 0
    assert requests.count(FIRST.url) == 3


def test_interruption_is_resumed_after_durable_host_cooldown(tmp_path):
    clock, store = Clock(), RawStore(tmp_path/'capture')
    def interrupted(url, **_):
        if url == SECOND.url:
            raise KeyboardInterrupt
        return response(url, ROBOTS if url.endswith('/robots.txt') else b'<p>first</p>')
    kwargs = dict(pause=clock.pause, clock=clock.time)
    with pytest.raises(KeyboardInterrupt):
        capture_batch([FIRST,SECOND], store, fetch=interrupted, **kwargs)
    cooldown = capture_batch([FIRST,SECOND], store, fetch=interrupted, **kwargs)
    assert cooldown['items'][0]['reused'] and cooldown['items'][1]['status'] == 'deferred'
    clock.pause(100)
    result = capture_batch([FIRST,SECOND], store, fetch=lambda u, **kw: response(u, ROBOTS), **kwargs)
    assert result['allSourcesSucceeded'] and result['attemptedSources'] == 1
    assert result['items'][1]['attempts'] == 2


def test_denials_and_unreviewed_redirects_never_retry(tmp_path):
    clock, store = Clock(), RawStore(tmp_path/'capture')
    calls = []
    def fetch(url, **_):
        calls.append(url)
        if url == FIRST.url:
            raise FetchError('access_denied')
        return response(SECOND.url if url.startswith('https://other.') else url, ROBOTS)
    kwargs = dict(fetch=fetch, pause=clock.pause, clock=clock.time)
    result = capture_batch([FIRST,SECOND], store, **kwargs)
    assert [r['error'] for r in result['items']] == ['access_denied','unexpected_source_redirect']
    clock.pause(500)
    assert capture_batch([FIRST,SECOND], store, **kwargs)['attemptedSources'] == 0
    assert len(calls) == 3


def stalled_download(url, policy, folder):
    (folder/'body').write_bytes(b'incomplete staged response')
    time.sleep(20)


def test_fetch_deadline_covers_stalled_child_even_with_partial_bytes(monkeypatch):
    monkeypatch.setattr('app.program_catalog_batch_fetch._download', stalled_download)
    started = time.monotonic()
    with pytest.raises(FetchError, match='timeout'):
        bounded_fetch(FIRST.url, FetchPolicy(frozenset({FIRST.host})), timeout=0.25)
    assert time.monotonic() - started < 5


def reviewed(kind):
    body, review = source(kind)
    return body, ProgrammeSource(review['key'], review['university_id'], review['year'], review['url'], review)


@pytest.mark.postgres
def test_publication_uses_exact_reviewed_capture_and_quarantines_new_bytes(postgres_engine, tmp_path):
    body, hse = reviewed('hse')
    pending = select_sources(2027, ['itmo-announcements-2027'])[0]
    staged, published = RawStore(tmp_path/'capture'), RawStore(tmp_path/'raw')
    def capture_at(store, payload):
        return capture_batch([hse,pending], store, pause=lambda _: None, fetch=lambda url, **kw:
                             response(url, ROBOTS if url.endswith('/robots.txt') else payload))
    capture_at(staged, body)
    first = publish_batch(postgres_engine,[hse,pending],published,captured=staged)
    assert [r['outcome'] for r in first['items']] == ['published','review_required']
    assert not first['allSourcesSucceeded'] and not first['completeUniversityCatalog']
    repeat = publish_batch(postgres_engine,[hse],published,captured=staged)
    assert repeat['items'][0]['outcome'] == 'unchanged'
    assert repeat['items'][0]['revisionId'] == first['items'][0]['revisionId']
    changed = RawStore(tmp_path/'changed')
    capture_at(changed, body + b' ')
    result = publish_batch(postgres_engine,[hse],published,captured=changed)
    assert result['items'][0]['error'] == 'catalog_original_hash_mismatch'
    with Session(postgres_engine) as db:
        assert db.scalar(select(ProgramCatalogPublication.revision_id)) == first['items'][0]['revisionId']
        assert db.scalar(select(func.count()).select_from(ProgramCatalogRevision)) == 1


@pytest.mark.postgres
def test_original_batch_isolates_missing_sources_and_replays_in_database(postgres_engine, tmp_path):
    hse_body, hse = reviewed('hse')
    sgu_body, sgu = reviewed('sgu')
    other = replace(hse, key='synthetic-unavailable', review=hse.review | {'original_sha256': 'a'*64})
    originals, raw_store = tmp_path/'originals', RawStore(tmp_path/'raw')
    originals.mkdir()
    for entry, data in ((hse,hse_body),(sgu,sgu_body)):
        (originals/(entry.review['original_sha256']+'.html')).write_bytes(data)
    first = publish_batch(postgres_engine,[other,hse],raw_store,originals=originals)
    assert [r['outcome'] for r in first['items']] == ['rejected','published']
    assert not first['allSourcesSucceeded']
    archive = publish_batch(postgres_engine,[sgu],raw_store,originals=originals)
    assert archive['items'][0]['outcome'] == 'published'
    repeat = publish_batch(postgres_engine,[hse],raw_store,originals=originals)
    assert repeat['items'][0]['outcome'] == 'unchanged'
    assert repeat['items'][0]['revisionId'] == first['items'][1]['revisionId']
    with Session(postgres_engine) as db:
        assert db.scalar(select(func.count()).select_from(ProgramCatalogRevision)) == 2
        assert db.scalar(select(func.count()).select_from(ProgramCatalogPublication)) == 2


def test_batch_cli_rejects_sqlite_before_creating_storage(tmp_path, monkeypatch, capsys):
    from app.program_catalog_batch import main
    database, raw = tmp_path/'should-not-exist.db', tmp_path/'raw'
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{database}')
    assert main(['publish','--year','2027','--reviewed-originals',str(tmp_path),'--raw-store',str(raw)]) == 1
    assert 'catalog_import_requires_postgresql' in capsys.readouterr().out
    assert not database.exists() and not raw.exists()
