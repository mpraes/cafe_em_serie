from cafe_em_serie.quality import CheckReport, ScanReport, decide


def report(*checks, executed=True, scan_status="passed", error=None):
    return ScanReport(
        executed=executed,
        scan_status=scan_status,
        checks=[CheckReport(name=name, outcome=outcome, check_type="failed_rows") for name, outcome in checks],
        error=error,
    )


def test_checks_criticos_aprovados_liberam_coleta_bem_sucedida():
    assert decide("success", report(("oferta completa", "PASSED"))) == "approved"


def test_falha_critica_rejeita():
    assert decide("success", report(("preço ausente", "FAILED"))) == "rejected"


def test_aviso_nao_rejeita():
    result = report(("oferta completa", "PASSED"), ("variação de preço", "WARNED"))
    result.scan_status = "warned"

    assert decide("success", result) == "approved"


def test_erro_do_scan_nao_aprova():
    failed_scan = ScanReport(executed=False, scan_status="error", error="conexão recusada")

    assert decide("success", failed_scan) == "pending"
    assert decide("error", failed_scan) == "pending"


def test_coleta_com_falha_nao_e_aprovada_mesmo_com_checks_ok():
    assert decide("error", report(("oferta completa", "PASSED"))) == "rejected"
    assert decide("unavailable", report(("oferta completa", "PASSED"))) == "rejected"


def test_scan_sem_checks_nao_aprova():
    assert decide("success", report()) == "pending"
