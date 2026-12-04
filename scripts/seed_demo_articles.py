#!/usr/bin/env python3
"""Seed demo coverage so the dashboards have something to show.

    DATABASE_URL="sqlite:///demo.db" python scripts/seed_demo_articles.py --apply

Everything here is invented. The people, the party and the outlets do not
exist, and that is deliberate: this file fabricates accusations, and putting
fabricated words in a real politician's mouth would be a different thing
entirely -- these screenshots get shown to people, and demo data has a way of
being read as reporting.

Institutions and cities are real, because they are not quoted and because the
entity registry recognises them, which is what makes the Entities view show
anything at all.

The attack sentences are written to satisfy `analyze_attack_text`, which is
deliberately strict: it wants the target, an explicit attack verb, and a named
attacker in one sentence before it will call something an attack. Demo text
that only gestures at conflict produces an empty war room, which is a worse
demo than no demo.
"""

import argparse
import datetime
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import settings
from src.operations.dsn import redact_url
from src.clock import utc_now
from src.ingestion.rss_fetcher import RawArticle
from src.models.database import create_all_tables, get_engine, get_session_factory
from src.processing.pipeline import ProcessingPipeline

# -- the invented cast -----------------------------------------------------

JOURNALIST = "Ана Петровска"
PARTY = "Граѓански Фронт"
PARTY_SHORT = "ГФ"
MP = "Дарко Јанкулоски"
MINISTER = "Елена Трајковска"
SPOKESPERSON = "Бојан Ристески"
RIVAL = "Сања Доневска"

OUTLETS = [
    {
        "name": "ДЕМО Весник",
        "url": "https://demo-vesnik.invalid",
        "leaning": "centre",
        "reliability": 0.75,
    },
    {
        "name": "ДЕМО Портал 24",
        "url": "https://demo-portal24.invalid",
        "leaning": "opposition-leaning",
        "reliability": 0.55,
    },
]


def _story(day: int, outlet: int, title: str, content: str) -> dict:
    return {"day": day, "outlet": outlet, "title": title, "content": content}


STORIES = [
    # ---- attacks on the journalist client ------------------------------
    _story(0, 1,
        f"{MP} ја обвини {JOURNALIST} за пристрасно известување",
        f"Пратеникот {MP} ја обвини {JOURNALIST} дека свесно ги премолчува "
        f"фактите во својите текстови за буџетот. „Таа работи за нечиј "
        f"интерес, не за јавноста“, рече {MP} на прес-конференција во "
        f"Собранието. {JOURNALIST} до моментот на објавување не одговори."),
    _story(2, 0,
        f"{MINISTER} ја критикува {JOURNALIST} по текстот за тендерите",
        f"Министерката {MINISTER} ја критикува {JOURNALIST} поради текстот за "
        f"јавните набавки, тврдејќи дека содржи невистини. Здружението на "
        f"новинари побара институциите да не вршат притисок врз новинарите."),
    _story(5, 1,
        f"{SPOKESPERSON} побара оставка од уредништвото поради {JOURNALIST}",
        f"Портпаролот {SPOKESPERSON} побара оставка од уредникот откако "
        f"{JOURNALIST} објави документ за трошоците. Тој ја нападна "
        f"{JOURNALIST} и ја нарече „лицемер“ во емисија синоќа."),
    _story(9, 1,
        f"Нова серија напади врз {JOURNALIST} на социјалните мрежи",
        f"По објавата за јавните набавки, {JOURNALIST} е предмет на организирани "
        f"напади. {MP} ја обвини дека е „предавник“ на националните интереси."),
    # ---- attacks on the party client -----------------------------------
    _story(1, 0,
        f"{MINISTER} го обвини {PARTY} за блокада на реформите",
        f"Министерката {MINISTER} го обвини {PARTY} дека го блокира усвојувањето "
        f"на реформскиот пакет во Собранието. „Нивната цел е хаос, не реформи“, "
        f"изјави таа. Од {PARTY} демантираа."),
    _story(3, 1,
        f"{RIVAL} го критикува {PARTY} поради гласањето за буџетот",
        f"Пратеничката {RIVAL} го критикува {PARTY} поради одлуката да не го "
        f"поддржи буџетот. Таа зборуваше за „неспособност“ и „скандал“ во "
        f"работата на партијата."),
    _story(6, 0,
        f"Обвинувања за непотизам во локалните гранки на {PARTY}",
        f"{MINISTER} го нападна {PARTY} за судир на интереси при вработувања во "
        f"општините. Партијата повика на истрага од надлежните институции."),
    _story(11, 1,
        f"{RIVAL} побара оставка од раководството на {PARTY}",
        f"{RIVAL} побара оставка од раководството на {PARTY} по аферата со "
        f"тендерот во Битола. Таа го обвини {PARTY} за злоупотреба на функцијата."),
    # ---- neutral institutional coverage --------------------------------
    _story(0, 0,
        "Собранието ја закажа седницата за измените на Законот за јавни набавки",
        "Собранието на Република Северна Македонија ја закажа седницата за "
        "измените на Законот за јавни набавки за следната недела. Владата го "
        "достави предлогот минатиот месец."),
    _story(1, 1,
        "Министерството за финансии ги објави податоците за приходите",
        "Министерството за финансии ги објави кварталните податоци за буџетските "
        "приходи. Народната банка очекува стабилен раст до крајот на годината."),
    _story(2, 0,
        "Уставниот суд ќе расправа по иницијативата за изборниот праг",
        "Уставниот суд ќе расправа по иницијативата за изборниот праг на "
        "следната седница. Државната изборна комисија достави мислење."),
    _story(4, 0,
        "Владата усвои програма за енергетска ефикасност",
        "Владата усвои програма за енергетска ефикасност во јавните згради. "
        "Проектот ќе се спроведува во Скопје, Битола и Тетово."),
    _story(4, 1,
        "Европската унија го поздрави напредокот во правосудството",
        "Европската унија го поздрави напредокот во реформите во правосудството. "
        "Извештајот беше претставен во Брисел."),
    _story(7, 0,
        "Државниот завод за статистика објави нови податоци за невработеноста",
        "Државниот завод за статистика објави дека невработеноста продолжува да "
        "опаѓа. Најголем пад е забележан во Куманово и Прилеп."),
    _story(8, 1,
        "Расправа во Собранието за измените во Законот за медиуми",
        "Во Собранието се водеше расправа за измените во Законот за медиуми. "
        "Здружението на новинари побара поголема заштита на изворите."),
    _story(10, 0,
        "Министерството за правда предложи измени во кривичниот законик",
        "Министерството за правда предложи измени во кривичниот законик кои се "
        "однесуваат на клеветата. Јавното обвинителство достави забелешки."),
    _story(12, 1,
        "Народната банка ја задржа каматната стапка",
        "Народната банка ја задржа основната каматна стапка непроменета. "
        "Одлуката беше очекувана од аналитичарите."),
    _story(13, 0,
        "Државната комисија за спречување на корупцијата отвори предмет",
        "Државната комисија за спречување на корупцијата отвори предмет по "
        "пријава за судир на интереси во јавно претпријатие во Скопје."),
    # ---- favourable coverage, so the mix is not all negative -----------
    _story(3, 0,
        f"{PARTY} претстави план за дигитализација на локалната администрација",
        f"{PARTY} претстави план за дигитализација на локалната администрација. "
        f"Планот предвидува електронски услуги во сите општини до 2028 година."),
    _story(7, 1,
        f"{JOURNALIST} доби награда за истражувачко новинарство",
        f"{JOURNALIST} ја доби годишната награда за истражувачко новинарство за "
        f"серијалот за јавните набавки. Жирито ја истакна документираноста."),
    _story(10, 1,
        f"{PARTY} и невладиниот сектор потпишаа меморандум за транспарентност",
        f"{PARTY} потпиша меморандум за транспарентност со неколку здруженија. "
        f"Документот предвидува објавување на трошоците на кампањата."),
]


def build(now: datetime.datetime) -> list[RawArticle]:
    articles: list[RawArticle] = []
    for index, story in enumerate(STORIES):
        outlet = OUTLETS[story["outlet"]]
        published = now - datetime.timedelta(days=story["day"], hours=(index % 9) + 6)
        article = RawArticle(
            url=f"{outlet['url']}/demo/{index + 1}",
            title=story["title"],
            content=story["content"],
            author="ДЕМО редакција",
            published_at=published,
            fetched_at=now,
            language="mk",
            source_name=outlet["name"],
            source_url=outlet["url"],
            source_country_code="mk",
            source_type="news",
            source_reliability_score=outlet["reliability"],
            source_political_leaning=outlet["leaning"],
            source_ownership="Demo data, not a real outlet",
            ingestion_method="demo_seed",
        )
        article.compute_hash()
        articles.append(article)
    return articles


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    if "newsintel.db" in settings.database_url and "DATABASE_URL" not in os.environ:
        print("Refusing to seed demo coverage into the default database.")
        print("Set DATABASE_URL to a throwaway file first.")
        return 2

    articles = build(utc_now())
    print(f"database: {redact_url(settings.database_url)}")
    print(f"built {len(articles)} demo articles across {len(OUTLETS)} invented outlets")
    if not args.apply:
        for article in articles[:5]:
            print(f"  {article.published_at:%Y-%m-%d}  {article.title[:72]}")
        print("\nDry run. Re-run with --apply to write them.")
        return 0

    engine = get_engine(settings.database_url)
    create_all_tables(engine)
    session_factory = get_session_factory(engine)
    with session_factory() as session:
        pipeline = ProcessingPipeline(session)
        stats = pipeline.ingest_articles(articles)
    print(f"ingested: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
