"""Strategi penanggung pembayaran dan resolver yang dapat diperluas."""

from .interfaces import PaymentProcessor, PaymentProcessorResolver


def _validated_total(total):
    if isinstance(total, bool) or not isinstance(total, (int, float)) or total < 0:
        raise ValueError('Total tagihan harus berupa angka non-negatif.')
    return total


class GeneralPayment(PaymentProcessor):
    label = 'Umum'

    def amounts(self, total):
        total = _validated_total(total)
        return 0, total


class BPJSPayment(PaymentProcessor):
    label = 'BPJS'
    payment_method = 'BPJS'
    payment_status = 'BPJS_COVERED'

    def amounts(self, total):
        total = _validated_total(total)
        return total, 0


class PaymentProcessorRegistry(PaymentProcessorResolver):
    """Registry sederhana; strategi baru dapat didaftarkan tanpa mengubah billing."""

    def __init__(self, selector=None):
        self._selector = selector or self._default_selector
        self._processor_types = {}

    @staticmethod
    def _default_selector(appointment):
        coverage_type = getattr(appointment, 'coverage_type', None)
        if coverage_type:
            return coverage_type
        return 'bpjs' if getattr(appointment, 'insurance', False) else 'general'

    def register(self, coverage_type, processor_type):
        if not isinstance(processor_type, type) or not issubclass(processor_type, PaymentProcessor):
            raise TypeError('Processor harus mengimplementasikan PaymentProcessor.')
        self._processor_types[coverage_type] = processor_type
        return self

    def resolve_type(self, coverage_type):
        try:
            processor_type = self._processor_types[coverage_type]
        except KeyError as error:
            raise ValueError(f"Jenis pembiayaan '{coverage_type}' belum didaftarkan.") from error
        return processor_type()

    def resolve(self, appointment):
        coverage_type = self._selector(appointment)
        return self.resolve_type(coverage_type)

    def supported_types(self):
        return {
            coverage_type: getattr(processor_type, 'label', coverage_type.replace('_', ' ').title())
            for coverage_type, processor_type in self._processor_types.items()
        }


def create_default_payment_resolver(extra_processors=None):
    registry = (PaymentProcessorRegistry()
                .register('general', GeneralPayment)
                .register('bpjs', BPJSPayment))
    for coverage_type, processor_type in (extra_processors or {}).items():
        registry.register(coverage_type, processor_type)
    return registry
