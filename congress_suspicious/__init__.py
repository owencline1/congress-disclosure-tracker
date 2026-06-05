"""congress_suspicious — flag congressional stock trades that match red-flag patterns.

IMPORTANT (read this before trusting any number this package prints):
The score is the *share of a member's trades that trip our red-flag rules*.
It is NOT a probability that anyone committed a crime. Insider trading is a
legal finding that requires proving trades were made on material non-public
information in breach of a duty — something disclosure data cannot establish.
Treat every output as "trades worth a closer look," never as an accusation.
"""

__version__ = "0.1.0"
