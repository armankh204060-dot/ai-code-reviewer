# AI Code Reviewer & Multi-Language Analyzer

An intelligent code analysis platform built with Python and Streamlit. It combines static analysis, security checks, complexity estimation, AI-powered suggestions, optional Docker sandbox execution, and downloadable PDF reports.

## Overview

AI Code Reviewer helps developers identify potential bugs, code-quality issues, security risks, and maintainability problems through a unified interface.

It supports multiple programming languages, provides detailed analysis results, and maintains a local history of code reviews.

## Key Features

### 1. Static Code Analysis
- Python AST-based syntax and structural analysis.
- Ruff linting for Python code quality.
- Radon maintainability and cyclomatic complexity metrics.
- Heuristic time and space complexity estimation.

### 2. Security Analysis
- Potential hardcoded secret detection.
- Detection of selected dangerous functions and code patterns.
- Security findings with severity and source-line information.
- Security findings included in the review interface and PDF reports.

**Important:** Security scanning is pattern-based. It is not a complete security audit and may produce false positives or miss vulnerabilities.

### 3. Multi-Language Analysis
- Language detection and source submission.
- Compiler or syntax checks for configured languages.
- Support for advisory AI reviews where available.

### 4. AI-Powered Code Review
- Google Gemini integration.
- AI-generated improvement suggestions.
- Advisory feedback on code quality and potential issues.
- Configurable model and timeout.

AI suggestions are advisory and should be manually verified.

### 5. Docker Sandbox Execution
- Optional isolated Python code execution.
- Execution diagnostics and timeout reporting.
- Resource restrictions and disabled networking.
- No fallback to executing submitted code directly on the host.

Docker execution is disabled by default.

### 6. Reports and History
- Transparent scoring system.
- SQLite-based local review history.
- Downloadable PDF reports.
- Dashboard metrics and review summaries.

### 7. GitHub Integration
- GitHub App OAuth integration.
- Read-only repository access.
- Repository browsing and pull-request diff analysis.
- GitHub code can be reviewed through the existing analysis pipeline.

The integration does not perform repository writes, commits, merges, or pull-request comments.

## Supported Languages

Python, C, C++, Java, JavaScript, TypeScript, HTML, CSS, SQL, Go, Rust, PHP, Ruby, Kotlin, Swift, Dart, R, Shell, PowerShell, and Lua.

### Analysis Coverage

| Language | Analysis |
|---|---|
| Python | AST, Ruff, Radon, complexity estimates, security checks |
| C / C++ | Configured compiler syntax checks |
| Java | Configured compiler syntax checks |
| JavaScript | Node.js syntax checks |
| Rust | Rust compiler syntax checks |
| Other supported languages | Language detection and available advisory analysis |

Note: Language detection does not mean every language has a dedicated compiler or static analyzer.

## Scoring System

| Category | Maximum Points |
|---|---:|
| Syntax validity | 15 |
| Ruff static analysis | 30 |
| Radon maintainability | 20 |
| Verified test execution | 35 |
| **Total** | **100** |

Unavailable analysis categories are excluded from the evaluated maximum. Partial scores should not be interpreted as complete code-quality scores.

Complexity estimates and advisory AI findings do not directly determine the score.

## Technology Stack

- **Language:** Python
- **Frontend:** Streamlit
- **Static Analysis:** AST, Ruff, Radon
- **AI Integration:** Google Gemini
- **Sandbox:** Docker
- **Database:** SQLite
- **Reporting:** PDF generation
- **Testing:** Pytest

## Project Structure

```text
ai-code-reviewer/
│
├── app.py
├── src/
│   ├── ai/
│   ├── analyzers/
│   ├── languages/
│   ├── reporting/
│   ├── sandbox/
│   ├── scoring/
│   ├── storage/
│   ├── application.py
│   ├── config.py
│   ├── github_repo.py
│   ├── models.py
│   ├── security_analyzer.py
│   └── validators.py
│
├── sandbox/
├── tests/
├── requirements.lock
├── pyproject.toml
└── README.md
```

## Installation

### Prerequisites

- Python 3.12 or newer
- Git (optional, for repository workflows)
- Docker Desktop (optional, for sandbox execution)

### Windows PowerShell

Clone or download the project and open its directory.

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install project dependencies:

```powershell
pip install --require-hashes -r requirements.lock
pip install --no-deps "pytest-mock>=3.14.0"
```

## Run Application

```powershell
python -m streamlit run app.py
```

Open the local URL displayed in the terminal.

## Gemini Configuration

Configure your Gemini API key through the ignored `.env` file or process environment.

```env
GEMINI_API_KEY=your_api_key
GEMINI_MODEL=your_configured_model
GEMINI_TIMEOUT_SECONDS=30
```

Never commit API keys or other secrets to GitHub.

## Docker Sandbox Setup

Docker execution is optional and disabled by default.

Check Docker availability:

```powershell
docker info
```

Build the sandbox image:

```powershell
docker build --pull -t ai-code-reviewer-sandbox:0.1.0 -f .\sandbox\Dockerfile .\sandbox
```

Enable Docker for the current PowerShell session:

```powershell
$env:DOCKER_ENABLED = "true"
$env:DOCKER_IMAGE = "ai-code-reviewer-sandbox:0.1.0"
```

Start the application:

```powershell
python -m streamlit run app.py
```

The application is designed to fail closed when Docker is unavailable. It does not execute submitted code on the host as a fallback.

## GitHub Integration

The application supports GitHub App OAuth for read-only repository workflows.

Configured callback URL for local development:

```text
http://localhost:8501/
```

GitHub App credentials and private keys must be configured securely through environment variables. Never publish private keys or access tokens.

## Security Considerations

- Docker execution is opt-in.
- Submitted code is not executed directly on the host.
- Sandbox execution uses container restrictions.
- API keys and credentials should remain outside version control.
- AI-generated suggestions require manual verification.
- Pattern-based security findings are not proof of an exploitable vulnerability.
- Database operations use parameterized SQL.

## Testing

Run the complete automated test suite:

```powershell
python -m pytest -q
```

Run Ruff checks:

```powershell
ruff check app.py src tests
```

Latest verified test result:

```text
134 passed
0 failed
```

Test results may change as the project evolves.

## Current Project Status

- [x] Python static analysis
- [x] Multi-language source detection
- [x] Configured compiler syntax checks
- [x] Complexity estimation
- [x] Gemini AI review
- [x] Optional Docker sandbox
- [x] SQLite review history
- [x] PDF report generation
- [x] Transparent scoring
- [x] Security scan integration
- [x] GitHub repository integration
- [x] Automated test suite

## Limitations

- Security analysis uses selected patterns and is not a complete security audit.
- Complexity values are heuristic estimates, not guaranteed Big-O proofs.
- Compiler checks depend on the required tools being installed and configured.
- Gemini results depend on API availability and model responses.
- Docker execution is limited to supported Python workflows.
- AI suggestions may be inaccurate and require developer review.

## Future Scope

- Advanced vulnerability detection using dedicated security tools.
- More language-specific static analyzers.
- Improved test generation and coverage analysis.
- CI/CD integration.
- Enhanced GitHub pull-request workflows.
- More detailed code-quality and security dashboards.

## License

Add an appropriate open-source license before distributing this project publicly.
