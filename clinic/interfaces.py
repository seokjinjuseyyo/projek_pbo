"""Kontrak kecil untuk dependency yang memang memiliki lebih dari satu implementasi."""

from abc import ABC, abstractmethod


class PaymentProcessor(ABC):
    """Kontrak strategi penanggung tagihan.

    Implementasi harus menerima total non-negatif dan mengembalikan tuple
    ``(coverage, payable)`` berupa angka non-negatif dengan jumlah sama dengan
    total. Cara transaksi (Tunai, Transfer, QRIS, atau Debit) bukan bagian dari
    kontrak ini.
    """

    # Kebijakan default untuk kategori yang meminta pembayaran mandiri.
    label = 'Pembayaran'
    payment_method = None
    payment_status = 'PAID'

    @abstractmethod
    def amounts(self, total):
        """Mengembalikan ``(tanggungan, jumlah yang dibayar pasien)``."""


class PaymentProcessorResolver(ABC):
    """Kontrak untuk memilih processor berdasarkan data appointment."""

    @abstractmethod
    def resolve(self, appointment):
        """Mengembalikan sebuah ``PaymentProcessor`` untuk appointment."""

    def resolve_type(self, coverage_type):
        raise NotImplementedError('Resolver ini tidak mendukung pendaftaran tipe pembayaran.')

    def register(self, coverage_type, processor_type):
        raise NotImplementedError('Resolver ini tidak mendukung pendaftaran strategi.')

    def supported_types(self):
        return {}
