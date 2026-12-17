from src.security_analyzer import SecurityAnalyzer
from src.models import MetricStatus, Severity


def codes(source, filename="sample.py"):
    result = SecurityAnalyzer().analyze(source, filename)
    assert result.status == MetricStatus.VERIFIED
    assert result.files_scanned == 1
    return {finding.code for finding in result.findings}


def test_sql_injection_fstring():
    assert "SQL_INJECTION_FSTRING" in codes(
        'cursor.execute(f"SELECT * FROM users WHERE id={user_id}")'
    )


def test_sql_injection_concatenation():
    assert "SQL_INJECTION_CONCAT" in codes(
        'cursor.execute("SELECT * FROM users WHERE id=" + user_id)'
    )


def test_xss_patterns():
    found = codes(
        "element.innerHTML = userInput;\n"
        "document.write(userInput);\n"
        "node.dangerouslySetInnerHTML = value;\n",
        "sample.js",
    )
    assert {
        "XSS_INNERHTML",
        "XSS_DOCUMENT_WRITE",
        "XSS_DANGEROUS_HTML",
    } <= found


def test_request_controlled_file_path():
    assert "PATH_TRAVERSAL_RISK" in codes(
        "open(request.args.get('file'))"
    )


def test_weak_hash_warning():
    assert "WEAK_HASH_ALGORITHM" in codes(
        "digest = hashlib.md5(data).hexdigest()"
    )


def test_existing_security_checks_remain_available():
    found = codes(
        'password = "verysecretpassword123"\n'
        "eval(user_input)\n"
        "pickle.loads(data)\n"
        "os.system(command)\n"
        "requests.get(url, verify=False)\n"
    )
    assert {
        "HARDCODED_SECRET",
        "USE_OF_EVAL",
        "UNSAFE_PICKLE",
        "OS_COMMAND_EXECUTION",
        "SSL_VERIFICATION_DISABLED",
    } <= found


def test_findings_are_potential_and_have_line_numbers():
    result = SecurityAnalyzer().analyze(
        "element.innerHTML = userInput;\n", "sample.js"
    )
    assert result.findings
    assert all(f.confidence == "potential" for f in result.findings)
    assert all(f.line == 1 for f in result.findings)
    assert all(f.severity == Severity.WARNING for f in result.findings)
