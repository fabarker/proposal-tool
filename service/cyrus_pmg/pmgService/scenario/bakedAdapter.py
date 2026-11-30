"""ScenarioPort served from the bake — the fast path.

``resolve_portfolio`` is a dictionary lookup into a slice file produced by
``bake.py``: no analytics, no database, no engine import on the read path.
A cold process serves any baked portfolio in about a millisecond, against ~97s
to compute one live (255s before the Tier 0 fixes).

Everything else the port owes is already cheap and stays local: the schema and
its rules, the advisor directory, the sleeve library.

A miss - an unbaked combination, or a currency the bake does not cover -
raises AnalyticsError, which the UI renders as a column error with Retry.
There is no second source of analytics: the bake is produced elsewhere and
delivered to this service, and nothing here computes a figure (D126).

Exports (D67): the workbook and the deck are written from the payloads this
adapter just served, plus the per-asset estimates recorded beside the slices,
so an export costs milliseconds and imports no analytics.
"""

from __future__ import annotations

import os
import threading

from . import advisors, assetEstimates, bake, rules, sleeves
from .types import AnalyticsError, BasisInput, MandateInput, PortfolioKey
from .workbook import writeWorkbook


class BakedScenarioPort:
    """The eight methods, served from precomputed results."""

    def __init__(self, storeDirectory: str = None, warm: bool = True):
        self._dir = bake.storeDir(storeDirectory)
        self._lock = threading.RLock()
        self._slices = {}
        self._manifest = None
        self._counted = None
        if warm:
            # The static tables (the supplied weight universe behind the
            # availability set) cost ~450ms to build on first touch. Doing it
            # on a daemon thread at construction keeps that off the first
            # request, so a freshly started process answers immediately.
            threading.Thread(target=self._warm, name='scenario-warm',
                             daemon=True).start()

    def _warm(self) -> None:
        try:
            for currency in rules.CURRENCIES:
                rules.availability(BasisInput(currency=currency, hedging='Hedged'), None)
            self.coverage()
        except Exception:                              # noqa: BLE001 - best effort
            pass

    # ---------------------------------------------------------------- store --
    def _manifestData(self) -> dict:
        if self._manifest is None:
            self._manifest = bake.readJson(
                os.path.join(self._dir, 'manifest.json'), default={}) or {}
        return self._manifest

    def _slice(self, currency: str, hedging: str) -> dict:
        """Load one (currency, hedging) slice, memoised for the process."""
        key = (currency, hedging)
        with self._lock:
            if key not in self._slices:
                held = bake.readJson(
                    bake.slicePath(self._dir, currency, hedging), default={}) or {}
                # every portfolio's categories in the universe's order, as the
                # allocation table shows them, whatever the bake's (D260)
                for payload in held.values():
                    if isinstance(payload, dict) and isinstance(payload.get('categories'), list):
                        payload['categories'] = rules.inCategoryOrder(payload['categories'])
                self._slices[key] = held
            return self._slices[key]

    def coverage(self) -> dict:
        """What the store holds - surfaced through describe().

        Falls back to counting the slice files when there is no manifest, so a
        store assembled by hand, or read while a bake is still running,
        describes itself truthfully rather than claiming nothing is baked.
        """
        manifest = self._manifestData()
        if manifest.get('portfoliosBaked'):
            return {
                'portfoliosBaked': manifest['portfoliosBaked'],
                'currencies': manifest.get('currencies', []),
                'bakedAt': manifest.get('updatedAt'),
            }
        with self._lock:
            if self._counted is None:
                total, currencies = 0, set()
                try:
                    names = sorted(os.listdir(self._dir))
                except OSError:
                    names = []
                for name in names:
                    if not name.endswith('.json') or name == 'manifest.json':
                        continue
                    payloads = bake.readJson(os.path.join(self._dir, name), default={}) or {}
                    if payloads:
                        total += len(payloads)
                        currencies.add(name.split('_')[0])
                self._counted = {'portfoliosBaked': total,
                                 'currencies': sorted(currencies),
                                 'bakedAt': manifest.get('updatedAt')}
            return dict(self._counted)

    # ------------------------------------------------------------- the port --
    def get_schema(self, basis: BasisInput, mandate: MandateInput, variant=None):
        mandateSize = mandate.mandateSize if mandate else None
        topAccountSize = mandate.topAccountSize if mandate else None
        # Availability means "baked": a portfolio that enumerated but never
        # completed its analytics is not offered, or a PWA would pick a column
        # that errors (D54).
        available = set(self._slice(basis.currency, basis.hedging))
        return rules.schemaPayload(basis, mandateSize, self.capabilities(),
                                   self.describe(), variant, topAccountSize,
                                   availableKeyStrs=available,
                                   entity=(mandate.entity or None) if mandate else None)

    def search_advisors(self, query: str, limit: int = 20):
        return advisors.searchAdvisors(query, limit)

    def validate_mandate(self, mandate: MandateInput) -> None:
        rules.validateMandate(mandate, advisors.advisorExists)

    def resolve_portfolio(self, basis: BasisInput, key: PortfolioKey):
        payload = self._slice(basis.currency, basis.hedging).get(key.toStr())
        if payload is not None:
            return payload
        raise AnalyticsError(
            '{} has not been baked for {} {}. Deliver a bake that covers this '
            'slice.'.format(
                rules.portfolioName(basis, key), basis.currency, basis.hedging))

    def list_sleeves(self, category: str, basis: BasisInput, variant: str, key=None, entity=None):
        return sleeves.listSleeves(category, variant, key, entity)

    def build_export(self, basis: BasisInput, mandate: MandateInput,
                     portfolios, implementation) -> bytes:
        """The workbook, written here rather than by the analytics library.

        Nothing is computed here (D67): every figure the export
        needs is in the payloads this adapter just served, and the per-asset
        estimates the assumptions sheet reports are recorded beside them. An
        export therefore costs milliseconds and imports nothing."""
        implementation = implementation or {}
        return writeWorkbook(basis, mandate, list(portfolios),
                             implementation.get('sleeves', {}),
                             rules.autoSleeveCategories(),
                             implementation.get('variant'),
                             bool(implementation.get('tacticalTilt')),
                             implementation.get('feeSchedule'),
                             implementation.get('feeLevel'),
                             implementation.get('includeFees', True),
                             bool(implementation.get('volPremium')),
                             assets=assetEstimates.forSlice(basis.currency, basis.hedging),
                             model=implementation.get('model'),
                             proposalId=implementation.get('proposalId'),
                             customFees=implementation.get('customFees'),
                             customFeesBy=implementation.get('customFeesBy'),
                             customFeesAt=implementation.get('customFeesAt'))

    def build_export_deck(self, basis: BasisInput, mandate: MandateInput,
                          portfolios, implementation) -> bytes:
        """The proposal deck (D122): the payloads the workbook is written
        from, rendered as slides by the shared builders. Imported on use, so
        a service that never exports a deck never loads python-pptx."""
        from .pptWriter import deckFromImplementation
        return deckFromImplementation(basis, mandate, portfolios, implementation)

    def capabilities(self) -> dict:
        return {'canExport': True, 'canEdit': True}

    def describe(self) -> dict:
        coverage = self.coverage()
        manifest = self._manifestData()
        # carry the analytics provenance recorded at bake time, so the footer
        # still names the data version the figures were produced from. Only
        # the dataversion is read back: the stored `source` is a string frozen
        # at bake time, and echoing it would let a stale bake put superseded
        # wording (an old adapter or library name) back on screen.
        source = 'baked SAA analytics'
        dataversion = 'bake'
        for entry in (manifest.get('slices') or {}).values():
            described = entry.get('describe') or {}
            if described.get('dataversion'):
                dataversion = described['dataversion']
                break
        return {
            'adapter': 'baked',
            'source': source,
            'dataversion': '{} · {} portfolios baked{}'.format(
                dataversion, coverage['portfoliosBaked'],
                ' · ' + ', '.join(coverage['currencies']) if coverage['currencies'] else ''),
            'asOf': (coverage['bakedAt'] or '')[:10],
        }
