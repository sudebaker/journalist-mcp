"""Static, reviewed source registry; never accepts arbitrary remote URLs."""
from dataclasses import dataclass
from datetime import date
import re

HOST = "https://contrataciondelsectorpublico.gob.es"
HACIENDA = "https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/"

@dataclass(frozen=True)
class Dataset:
    key: str
    earliest: int
    stem: str
    channel: str
    documentation: str
    kind: str = "atom_zip"

    @property
    def feed(self):
        if self.kind != "atom_zip":
            raise ValueError("dataset has no Atom feed")
        return f"{HOST}/sindicacion/sindicacion_{self.channel}/{self.stem}.atom"

    def package(self, period: str, today: date | None = None):
        today = today or date.today()
        if self.kind == "xlsx":
            if period != "snapshot":
                raise ValueError("buyers dataset requires period=snapshot")
            return f"{HOST}/datosabiertos/OrganosContratacion.xlsx"
        if not re.fullmatch(r"[0-9]{4}(-[0-9]{2})?", period):
            raise ValueError("expected YYYY or YYYY-MM")
        year = int(period[:4])
        month = int(period[5:]) if len(period) == 7 else None
        if not self.earliest <= year <= today.year or (
            month is not None and (not 1 <= month <= 12 or (year == today.year and month > today.month))
        ):
            raise ValueError("period outside dataset calendar")
        return f"{HOST}/sindicacion/sindicacion_{self.channel}/{self.stem}_{period.replace('-', '')}.zip"

DATASETS = {
    "placsp_profiles": Dataset("placsp_profiles", 2012, "licitacionesPerfilesContratanteCompleto3", "643", HACIENDA + "LicitacionesContratante.aspx"),
    "placsp_aggregated": Dataset("placsp_aggregated", 2016, "PlataformasAgregadasSinMenores", "1044", HACIENDA + "LicitacionesAgregacion.aspx"),
    "placsp_minor": Dataset("placsp_minor", 2018, "contratosMenoresPerfilesContratantes", "1143", HACIENDA + "ContratosMenores.aspx"),
    "placsp_buyers": Dataset("placsp_buyers", 0, "OrganosContratacion", "", HACIENDA + "licitaciones_plataforma_contratacion.aspx", "xlsx"),
}
