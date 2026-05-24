"""
Nomiqon Python SDK — package build configuration.

Install for development::

    pip install -e .           # core only
    pip install -e ".[dev]"    # + testing / linting tools
    pip install -e ".[crewai]" # + CrewAI agent framework

"""

from pathlib import Path

from setuptools import find_packages, setup

HERE = Path(__file__).parent
README = (HERE / "README.md").read_text(encoding="utf-8")

setup(
    # ------------------------------------------------------------------
    # Identity
    # ------------------------------------------------------------------
    name="nomiqon-sdk",
    version="0.1.0",
    author="Nomiqon",
    author_email="developers@nomiqon.com",
    description=(
        "Machine-to-Machine (M2M) micro-payments on Solana for autonomous AI Agents"
    ),
    long_description=README,
    long_description_content_type="text/markdown",
    url="https://github.com/nomiqon/nomiqon-python-m2m-sdk",
    project_urls={
        "Documentation": "https://docs.nomiqon.com",
        "Source": "https://github.com/nomiqon/nomiqon-python-m2m-sdk",
        "Bug Tracker": "https://github.com/nomiqon/nomiqon-python-m2m-sdk/issues",
        "Changelog": "https://github.com/nomiqon/nomiqon-python-m2m-sdk/releases",
    },
    license="MIT",
    # ------------------------------------------------------------------
    # Package discovery
    # ------------------------------------------------------------------
    packages=find_packages(exclude=["blueprints*", "tests*", "docs*"]),
    package_data={"nomiqon_sdk": ["py.typed"]},   # PEP 561 marker
    include_package_data=True,
    # ------------------------------------------------------------------
    # Python version
    # ------------------------------------------------------------------
    python_requires=">=3.10",
    # ------------------------------------------------------------------
    # Core dependencies
    # ------------------------------------------------------------------
    install_requires=[
        "httpx>=0.27.0,<1.0.0",
        "python-dotenv>=1.0.0,<2.0.0",
        "pydantic>=2.0.0,<3.0.0",
    ],
    # ------------------------------------------------------------------
    # Optional extras
    # ------------------------------------------------------------------
    extras_require={
        # pip install "nomiqon-sdk[crewai]"
        "crewai": [
            "crewai>=0.80.0",
        ],
        # pip install "nomiqon-sdk[dev]"
        "dev": [
            "pytest>=8.0.0",
            "pytest-cov>=5.0.0",
            "mypy>=1.10.0",
            "ruff>=0.4.0",
            "types-requests",
        ],
    },
    # ------------------------------------------------------------------
    # PyPI classifiers
    # ------------------------------------------------------------------
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Internet :: WWW/HTTP",
        "Topic :: Office/Business :: Financial",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Operating System :: OS Independent",
        "Typing :: Typed",
    ],
    keywords=[
        "solana", "usdc", "payments", "web3",
        "ai-agents", "m2m", "nomiqon", "defi",
        "autonomous-agents", "micro-payments",
    ],
)
