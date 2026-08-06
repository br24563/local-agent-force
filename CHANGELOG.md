# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-08-06

### Added
- Professional README with comprehensive architecture documentation
- CONTRIBUTING.md guide for developers covering setup, testing, and design principles
- CHANGELOG.md (this file)
- Enhanced pyproject.toml with metadata, keywords, and classifiers
- GitHub issue templates (bug report, feature request)
- Coverage badge in README
- Improved logging documentation
- Contributing guidelines with development workflow

### Changed
- Updated version to 0.2.0
- Restructured README for better navigation and discoverability
- Added detailed troubleshooting section
- Enhanced installation instructions for different platforms
- Improved architecture documentation with message flow diagrams
- Better explanation of routing logic and parallel execution

### Fixed
- Documentation clarity on privacy and security features
- Better explanation of dependency isolation principles
- Clearer guidance on testing strategies

## [0.1.0] - Initial Release

### Added
- Local-first multi-agent AI workspace
- Intelligent routing: direct answers for simple queries, specialist teams for complex tasks
- CrewAI integration for parallel agent execution
- Ollama support for private, local model inference
- pywebview popup UI with console fallback
- File upload and staging capabilities
- Conversation history management
- Comprehensive test suite (~74% coverage)
- Type hints across all modules (mypy-clean)
- Privacy-first design: no telemetry, no cloud calls
- Pre-commit hooks for development
- CI/CD workflow (GitHub Actions)
- Path-traversal protection
- Non-blocking cancellation support
- Graceful degradation for different environments (WSL, SSH, headless)
- Rotating file logging
- Installable as a command-line tool

### Features
- Tiered routing based on prompt complexity
- Parallel specialist agent execution
- Synthesis specialist for result aggregation
- Customizable history window
- Multiple model support with fallback chain
- Environment-based configuration
- Support for Python 3.10–3.13
