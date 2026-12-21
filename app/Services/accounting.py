from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.config import settings
from app.models import (Invoice, InvoiceItem, CashTransaction, JournalEntry,
                        JournalDetail, AccountingAccount, GeneralParameter, Patient, ThirdParty)


def _money(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _account(db: Session, code: str):
    account = db.query(AccountingAccount).filter_by(code=code).first()
    if not account:
        raise HTTPException(409, f"No existe la cuenta contable requerida con código {code}. Configure el plan de cuentas antes de registrar movimientos.")
    return account


def _next_entry_number(db: Session) -> int:
    last = db.query(func.max(JournalEntry.entry_number)).scalar()
    return int(last or 0) + 1


def _post_entry(db: Session, transaction: CashTransaction, debit_account: AccountingAccount,
                credit_account: AccountingAccount, amount: float, description: str,
                reversal_of_id: int | None = None):
    entry = JournalEntry(transaction_id=transaction.id, entry_number=_next_entry_number(db),
                         entry_date=date.today(), description=description, reversal_of_id=reversal_of_id)
    db.add(entry)
    db.flush()
    db.add_all([
        JournalDetail(entry_id=entry.id, account_id=debit_account.id, debit=amount, credit=0),
        JournalDetail(entry_id=entry.id, account_id=credit_account.id, debit=0, credit=amount),
    ])
    db.flush()
    totals = db.query(func.sum(JournalDetail.debit), func.sum(JournalDetail.credit)).filter_by(entry_id=entry.id).one()
    if _money(totals[0] or 0) != _money(totals[1] or 0):
        raise HTTPException(409, "El asiento contable no cuadra. La operación fue revertida.")
    return entry


def create_invoice(db: Session, data, user_id: int) -> Invoice:
    try:
        if not db.get(Patient, data.patient_id):
            raise HTTPException(404, "Paciente no encontrado.")
        if data.third_party_id and not db.get(ThirdParty, data.third_party_id):
            raise HTTPException(404, "Tercero de facturación no encontrado.")
        cash = _account(db, "1.1.01")
        revenue = _account(db, "4.1.01")
        last = db.query(func.max(Invoice.sequence_number)).filter_by(
            establishment=data.establishment, emission_point=data.emission_point).scalar()
        sequence = int(last or 0) + 1
        subtotal = _money(sum(float(i.quantity) * float(i.unit_price) for i in data.items))
        param = db.query(GeneralParameter).filter_by(key="iva_rate").first()
        iva_rate = float(param.value) if param else settings.iva_rate
        iva = _money(subtotal * iva_rate)
        total = _money(subtotal + iva)
        invoice = Invoice(patient_id=data.patient_id, third_party_id=data.third_party_id,
                          issue_date=date.today(), establishment=data.establishment,
                          emission_point=data.emission_point, sequence_number=sequence,
                          subtotal=subtotal, iva_rate=iva_rate, iva_amount=iva, total=total, status="Emitido")
        db.add(invoice)
        db.flush()
        for item in data.items:
            line = _money(float(item.quantity) * float(item.unit_price))
            db.add(InvoiceItem(invoice_id=invoice.id, description=item.description,
                               quantity=item.quantity, unit_price=item.unit_price, line_total=line))
        transaction = CashTransaction(transaction_type="Ingreso", concept=f"Comprobante {data.establishment}-{data.emission_point}-{sequence:09d}",
                                      payment_method=data.payment_method, amount=total, user_id=user_id, invoice_id=invoice.id)
        db.add(transaction)
        db.flush()
        _post_entry(db, transaction, cash, revenue, total, f"Ingreso por comprobante {sequence}")
        db.commit()
        db.refresh(invoice)
        return invoice
    except Exception:
        db.rollback()
        raise


def create_expense(db: Session, data, user_id: int) -> CashTransaction:
    try:
        cash = _account(db, "1.1.01")
        expense = db.get(AccountingAccount, data.expense_account_id)
        if not expense or expense.account_type != "Gasto":
            raise HTTPException(400, "Seleccione una cuenta contable de tipo Gasto.")
        transaction = CashTransaction(transaction_type="Egreso", concept=data.concept,
                                      payment_method=data.payment_method, amount=_money(data.amount),
                                      user_id=user_id, beneficiary=data.beneficiary,
                                      expense_account_id=expense.id)
        db.add(transaction)
        db.flush()
        _post_entry(db, transaction, expense, cash, transaction.amount, data.concept)
        db.commit()
        db.refresh(transaction)
        return transaction
    except Exception:
        db.rollback()
        raise


def cancel_invoice(db: Session, invoice: Invoice, reason: str, user_id: int):
    if invoice.status == "Anulado":
        raise HTTPException(409, "El comprobante ya está anulado.")
    original_tx = db.query(CashTransaction).filter_by(invoice_id=invoice.id).first()
    original_entry = db.query(JournalEntry).filter_by(transaction_id=original_tx.id).first() if original_tx else None
    if not original_tx or not original_entry:
        raise HTTPException(409, "No se encontró la transacción contable original.")
    details = db.query(JournalDetail).filter_by(entry_id=original_entry.id).all()
    try:
        reverse_tx = CashTransaction(transaction_type="Reverso", concept=f"Anulación de comprobante {invoice.id}: {reason}",
                                     payment_method=original_tx.payment_method, amount=original_tx.amount,
                                     user_id=user_id, invoice_id=invoice.id)
        db.add(reverse_tx)
        db.flush()
        reverse_entry = JournalEntry(transaction_id=reverse_tx.id, entry_number=_next_entry_number(db),
                                     entry_date=date.today(), description=f"Reverso: {reason}", reversal_of_id=original_entry.id)
        db.add(reverse_entry)
        db.flush()
        for detail in details:
            db.add(JournalDetail(entry_id=reverse_entry.id, account_id=detail.account_id,
                                 debit=detail.credit, credit=detail.debit))
        invoice.status = "Anulado"
        invoice.cancellation_reason = reason
        db.commit()
        db.refresh(invoice)
        return invoice
    except Exception:
        db.rollback()
        raise
