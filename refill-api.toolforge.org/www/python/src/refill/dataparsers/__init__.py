# isort: skip_file
# Keep the parser imports in their original order.
from .parseurl import ParseURL
from .download import Download
from .detectdeadlink import DetectDeadLink

from .title import Title
from .archiveis import ArchiveIs
from .citoid import Citoid

from .badauthors import BadAuthors
from .baddates import BadDates
from .parsespecial import ParseSpecial

from .doi import DOI
from .ncbi import NCBI
from .jstor import JSTOR
from .ris import RIS

from .arxiv import ArXiv

DefaultChain = [
    ArchiveIs(),  # Reject deprecated links before any metadata lookup.
    ParseURL(),
    Download(),
    DetectDeadLink(),
    Title(),
    # Citoid
    Citoid(),
    # Data cleaning
    BadAuthors(),
    BadDates(),
    ParseSpecial(),
    # RIS providers
    DOI(),
    NCBI(),
    JSTOR(),
    RIS(),
    ArXiv(),
    # Validate metadata after every enrichment provider has finished.
    BadAuthors(),
    BadDates(),
    ArchiveIs(),  # Also reject archive URLs introduced by metadata providers.
]
