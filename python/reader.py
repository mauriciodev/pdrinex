from .rinex_reader import read_rinex

def load(path: str):
    """Convenient wrapper for read_rinex()."""
    return read_rinex(path)