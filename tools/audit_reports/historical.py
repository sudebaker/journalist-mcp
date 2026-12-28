"""Cross-check older layouts against a second locator. Never infer a missing exercise."""
import re
from urllib.parse import unquote, urlsplit

from common.release_archive import digest
from official_sources.main import norm
from . import cyl
from .source import check


def record(source, url, title, page, issuer, *, year=None, ref=None, **extra):
    from .covers import VERSION
    check(12 <= len(title) <= 300 and not re.search(
        r"[0-9@:/=]|\b(?:firma|firmado|csv|dni|https?|hash|validacion)\b", norm(title)), "unsafe_title")
    identity = digest((norm(title)+"|"+str(year)+"|"+str(ref)).encode())
    return dict(key=source+":cover-"+identity, parser=VERSION, authority=source,
                subject=title, report_reference=ref, year=year, years=[] if year is None else [year],
                verification="cover_only", issuer_page=issuer, page=page, url=url,
                citation=url+f"#page={page}", navigation=[], resolution_status="not_verified",
                dates=dict(approved=None, signed=None, published=None),
                limits="Identificación documental parcial. Solo year acredita ejercicio. Sin contraste parlamentario.",
                **extra)


def castile(url, pages):
    check(len(pages) >= 3, "missing_index")
    text, plan, index = (" ".join(p.split()) for p in pages[:3])
    pattern = (r"Consejo de Cuentas de Castilla y León, en sesión celebrada el día " + cyl.DATE +
               r".{0,110}?adoptó el Acuerdo ([0-9]+)/(20\d\d), por el que se aprueba el informe "
               r"“([^”]+)”, correspondiente al Plan Anual de Fiscalizaciones para el ejercicio (20\d\d)\.")
    hits = re.findall(pattern, text, re.I)
    check(len(hits) == 1, "certificate_mismatch")
    date, num, year, title, period = hits[0]
    day = cyl.spanish(date.lower())
    check(day[:4] == year and f"CE_{num}_{year} " in unquote(url.split("/")[-1])
          and norm(plan).startswith("plan anual de fiscalizaciones "+period+" ")
          and norm(plan).endswith(" "+norm(title))
          and norm(index).startswith("consejo de cuentas de castilla y leon "+norm(title)+" indice "),
          "plan_mismatch")
    return record("cyl", url, title, 2, 1, ref=num+"/"+year, plan_year=int(period),
                  certificate_page=1, declared_session=day, index_page=3)


def repeated(source, url, pages, issuer):
    first = " ".join(pages[0].split())
    file = urlsplit(url).path.split("/")[-1]
    if source == "clm":
        hit = re.search(r"(Informe definitivo relativo al .+?), correspondientes al ejercicio (20\d\d) 2$",
                        " ".join(pages[1].split()))
        check(hit and len(pages) >= 3 and "_"+hit[2]+"_" in file and
              re.findall(r"20\d\d", first) == [hit[2]] and
              " ".join(pages[2].split()).endswith(hit[0][:-1]+"3") and
              set(re.findall(r"\b\w{5,}\b", norm(hit[1]))) <= set(re.findall(r"\w+", norm(first))), "footer_mismatch")
        return record(source, url, hit[1], 2, issuer, year=int(hit[2]), corroboration_page=3)
    check(len(pages) >= 6, "missing_index")
    index = " ".join(pages[2].split())
    header = " ".join(pages[5].split())
    first = first.partition(" Cod. Validación:")[0]
    hit = re.fullmatch(r"ACTUACIÓN \[(\d{7}-\d{2})\]", first)
    if hit:
        ref = hit[1]
        subject = re.match(re.escape(ref)+r" (Informe de fiscalización .+? Concello de (.+?)) ÍNDICE ", index)
        check(subject and file.startswith(ref+"_") and
              "concello"+cyl.words(" de "+subject[2]) in cyl.words(file)
              and header.startswith(ref+" "+subject[1]+" "), "municipality_mismatch")
        return record(source, url, subject[1], 3, issuer, ref=ref, corroboration_page=6)
    hit = re.match(r"EXERCICIO (20\d\d) \[(\d{7}-\d{2})\] APROBADO POLO PLENO SESIÓN ", first)
    subject = re.match(r"(Informe .+?) (20\d\d) ÍNDICE ", index)
    check(hit and subject and subject[2] == hit[1] and "_"+hit[1]+"_" in file
          and cyl.words(norm(subject[1]).replace(" das ", " ")) in cyl.words(file)
          and header.startswith(subject[1]+" "+hit[1]+" "), "index_mismatch")
    return record(source, url, subject[1], 3, issuer, year=int(hit[1]), ref=hit[2], corroboration_page=6)


def account(url, pages):
    check(len(pages) >= 10, "missing_scope")
    years = re.findall(r"ejercicio (20\d\d)\b", norm(pages[0]))
    check(len(years) == 2 and years[0] == years[1], "ambiguous_period")
    year = years[0]
    hit = re.search(r"se ha elaborado el presente (Informe de la Cuenta General de la Comunidad de Madrid) "
                    r"del ejercicio (20\d\d),", " ".join(pages[8].split()))
    check(hit and hit[2] == year and "cuenta general de la comunidad" in norm(pages[0])
          and "camara de cuentas de la comunidad de madrid" in norm(pages[8])
          and "el alcance temporal se circunscribe al ejercicio "+year+"." in norm(pages[9])
          and url.endswith("-cuenta-general-cm-"+year+".pdf"), "scope_mismatch")
    return record("madrid", url, hit[1], 9, 9, year=int(year), corroboration_page=10)


def opinion(url, pages, issuer):
    months = "urtarrilaren otsailaren martxoaren apirilaren maiatzaren ekainaren uztailaren abuztuaren irailaren urriaren azaroaren abenduaren".split()
    title = r"Dictamen sobre Contabilidades Electorales"
    hit = re.match(r"Hauteskundekontabilitateei buruzko Irizpena \(Eusko Legebiltzarrerako hauteskundeak, "
                   r"(20\d\d)ko ([a-z]+) (\d{1,2})a\) ("+title+r") \(Elecciones al Parlamento Vasco "
                   +cyl.DATE+r"\)", " ".join(pages[0].split()))
    check(hit and hit[2] in months and len(pages) >= 7, "opinion_mismatch")
    day = cyl.spanish(hit[5])
    check(day == f"{hit[1]}-{months.index(hit[2])+1:02d}-{int(hit[3]):02d}" and
          f"{hit[1]}ko {hit[2]} {hit[3]}ean" in norm(pages[6]) and
          url.endswith("Dictamen-de-Contabilidad-Electoral-Elecciones-al-Parlamento-Vasco.pdf"),
          "date_mismatch")
    return record("euskadi", url, hit[4]+" (Elecciones al Parlamento Vasco)",
                  1, issuer, election_date=day, corroboration_page=7)
