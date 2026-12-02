from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/billing")
INVOICE_TOTALS = {101: 2150, 102: 4200}


@router.get("/invoices/{invoice_id}")
def get_invoice(invoice_id: int):
    if invoice_id not in INVOICE_TOTALS:
        raise HTTPException(status_code=404, detail="Счёт не найден")
    return {"invoice": invoice_id, "total": INVOICE_TOTALS[invoice_id]}
