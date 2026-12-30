# TODO: dead code. remove?
class NotFoundError(Exception):
    def __init__(self, url):
        super().__init__(url)
        self.type = "notfound"


class NoTitleError(Exception):
    def __init__(self, url):
        super().__init__(url)
        self.type = "notitle"


class MissingPdfTitleError(NoTitleError):
    """The reference points to a PDF with no usable citation title."""


class MissingArchiveDateError(Exception):
    pass


# TODO: dead code. remove?
class ErrorPageError(Exception):
    def __init__(self, url):
        super().__init__(url)
        self.type = "errorpage"


class HomepageRedirectError(Exception):
    def __init__(self, url):
        super().__init__(url)
        self.type = "homepageredir"


class FetchError(Exception):
    def __init__(self, url, info=None):
        super().__init__(url)
        self.type = "fetcherror"
        self.info = {} if info is None else info


# TODO: dead code. remove?
class UnknownError(Exception):
    def __init__(self, url):
        super().__init__(url)
        self.type = "unknown"
