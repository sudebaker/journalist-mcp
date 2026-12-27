"""CIMCANET selector codes (not INE codes), canonical catalogue names and titles."""
from urllib.parse import parse_qs, urlsplit

REGIONS = {
    "01": ("Andalucía", "Comunidad Autónoma de Andalucía"),
    "02": ("Aragón", "Comunidad Autónoma de Aragón"),
    "03": ("Asturias", "Comunidad Autónoma del Principado de Asturias"),
    "04": ("Illes Balears", "Comunidad Autónoma de Illes Balears"),
    "05": ("Canarias", "Comunidad Autónoma de Canarias"),
    "06": ("Cantabria", "Comunidad Autónoma de Cantabria"),
    "07": ("Castilla y León", "Comunidad Autónoma de Castilla y León"),
    "08": ("Castilla-La Mancha", "Comunidad Autónoma de Castilla - La Mancha"),
    "09": ("Cataluña", "Comunidad Autónoma de Cataluña"),
    "10": ("Extremadura", "Comunidad Autónoma de Extremadura"),
    "11": ("Galicia", "Comunidad Autónoma de Galicia"),
    "12": ("Comunidad de Madrid", "Comunidad de Madrid"),
    "13": ("Región de Murcia", "Región de Murcia"),
    "14": ("Navarra", "Comunidad Foral de Navarra"),
    "15": ("Euskadi", "Comunidad Autónoma del País Vasco"),
    "16": ("La Rioja", "Comunidad Autónoma de La Rioja"),
    "17": ("Comunitat Valenciana", "Comunitat Valenciana"),
}


def region_title(release, month):
    address = urlsplit(release["url"])
    params = parse_qs(address.query, keep_blank_values=True)
    codes = params.get("comunidad", [])
    if (address.scheme != "https" or address.netloc != "serviciostelematicosext.hacienda.gob.es"
            or len(codes) != 1 or codes[0] not in REGIONS
            or params.get("ejercicio") != [release["period"][:4]]
            or params.get("periodo") != [month.capitalize()]):
        raise ValueError("Selector CIMCA incompatible")
    territory, title = REGIONS[codes[0]]
    if territory != release["territory"]:
        raise ValueError("Comunidad incorrecta")
    return title
