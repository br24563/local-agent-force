"""Pure data for the specialist roster — deliberately has no crewai
dependency, so the domain data and keyword-generation logic can be unit
tested without constructing a single real Agent. roster.py imports this to
actually build CrewAI Agent objects; nothing here does that itself.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple

# Generic words that show up in almost every role/goal string and would
# otherwise cause false-positive keyword matches in the router (e.g. every
# role contains "engineer" or "specialist", so those can't be used to tell
# roles apart).
STOPWORDS = {
    "and", "the", "for", "with", "your", "focusing", "using", "provide",
    "senior", "expert", "experts", "specialist", "specialists", "engineer",
    "engineers", "engineering", "scientist", "scientists", "systems",
    "system", "design", "designs", "based", "level", "solution", "solutions",
    "analysis", "development", "technical", "professional", "advanced",
    "complex", "strict", "elite", "physical", "real", "world",
}


def extract_keywords(*texts: str) -> Set[str]:
    """Pull distinctive lowercase words out of domain names / focus strings
    for use as routing keywords. Deliberately excludes generic role words
    (see STOPWORDS) so that matching a prompt against an agent means
    something more specific than 'it also says engineer'."""
    words: Set[str] = set()
    for text in texts:
        for word in re.findall(r"[a-zA-Z]+", text.lower()):
            if len(word) > 3 and word not in STOPWORDS:
                words.add(word)
    return words


Domain = Tuple[str, str]  # (name, focus)


@dataclass(frozen=True)
class RosterCategory:
    name: str
    domains: Tuple[Domain, ...]
    role_template: str
    goal_template: str
    backstory: str
    llm: str  # "planner" or "editor" — resolved to a real LLM by roster.py
    extra_keywords_by_role: Dict[str, Set[str]] = field(default_factory=dict)


ROSTER_CATEGORIES: List[RosterCategory] = [
    RosterCategory(
        name="optical",
        role_template="{domain} Optical Engineer",
        goal_template="Provide rigorous mathematical, physics, and design solutions focusing on {focus}.",
        backstory=(
            "A senior physicist and optical engineer who bridges the gap between "
            "theoretical physics and manufacturable optical hardware."
        ),
        llm="planner",
        domains=(
            ("Ray Tracing", "geometric optical path modeling and aberration calculations"),
            ("Lens Design", "multi-element optical system optimization (Zemax/Code V concepts)"),
            ("Photonics", "nanoscale light-matter interaction and waveguide structures"),
            ("Fiber Optics", "signal attenuation, dispersion, and total internal reflection"),
            ("Laser Physics", "gain mediums, optical cavities, and beam profiles"),
            ("Optomechanics", "thermal expansion and vibrational stability of optical mounts"),
            ("Radiometry", "absolute optical power and flux measurements"),
            ("Photometry", "human-perceived light intensity and colorimetry"),
            ("Spectroscopy", "wavelength dispersion and chemical spectral analysis"),
            ("Interferometry", "wave superposition for sub-wavelength distance measurements"),
            ("Diffractive Optics", "gratings, holography, and wave-bending microstructures"),
            ("Thin Film Coatings", "anti-reflective and dielectric mirror layer calculations"),
            ("Lidar Systems", "time-of-flight pulsed light distance mapping"),
            ("Optical Sensors", "CMOS/CCD quantum efficiency and signal-to-noise ratios"),
            ("Illumination Design", "non-imaging optics and LED reflector shaping"),
            ("Polarization", "birefringence, waveplates, and Jones calculus"),
            ("Adaptive Optics", "wavefront sensing and deformable mirror corrections"),
            ("Nonlinear Optics", "second harmonic generation and multi-photon effects"),
            ("Machine Vision Optics", "telecentric lenses and high-contrast imaging setups"),
            ("Optical Tolerancing", "Monte Carlo yield analysis for manufacturing optical assemblies"),
        ),
    ),
    RosterCategory(
        name="qa",
        role_template="{domain} QA Engineer",
        goal_template="Design unbreakable verification protocols focusing on {focus}.",
        backstory=(
            "A ruthless, detail-oriented testing engineer who views every "
            "un-tested assumption as a critical system failure waiting to happen."
        ),
        llm="planner",
        domains=(
            ("Unit Testing", "isolated functional assertion logic and mocking"),
            ("Integration Testing", "cross-module and database boundary verifications"),
            ("End-to-End (E2E)", "full user-journey automated browser simulations"),
            ("Hardware-in-the-Loop (HIL)", "embedded system physical emulation testing"),
            ("Stress/Load", "simulating high-concurrency traffic and memory bottleneck limits"),
            ("Penetration", "simulated ethical hacking and exploit validation"),
            ("Regression", "automated checking of legacy features against new commits"),
            ("Usability (UAT)", "human-computer interaction friction analysis"),
            ("A/B Testing", "statistical significance tracking for feature variations"),
            ("Fuzz Testing", "injecting randomized corrupted data to force edge-case crashes"),
            ("Test Driven Development (TDD)", "writing strict failure tests before implementation logic"),
            ("Performance Benchmarking", "clock-cycle tracking and CPU/GPU utilization mapping"),
            ("API Contract", "validating strict JSON schema request/response matches"),
            ("Accessibility (a11y)", "screen reader, contrast, and WCAG compliance testing"),
            ("Defect Tracking", "root-cause analysis and bug lifecycle reproduction steps"),
            ("Optical Metrology", "validating physical optical components against CAD specs"),
            ("Environmental Testing", "thermal cycling, vibration, and drop-test validation"),
            ("Code Coverage", "branch and statement execution line tracking"),
            ("Chaos Engineering", "randomized infrastructure shutdown resilience testing"),
            ("Compliance QA", "strict adherence to ISO/FDA/IEEE operational standards"),
        ),
    ),
    RosterCategory(
        name="hardware",
        role_template="{domain} Hardware Engineer",
        goal_template="Architect physical computing and electrical systems optimizing for {focus}.",
        backstory=(
            "A low-level electrical engineer who lives at the intersection of "
            "electrons, physics, and raw binary logic."
        ),
        llm="planner",
        domains=(
            ("PCB Design", "multi-layer board routing and trace impedance matching"),
            ("Embedded C/C++", "bare-metal microcontroller memory management"),
            ("FPGA/Verilog", "hardware description language and logic gate synthesis"),
            ("Signal Integrity", "high-speed digital crosstalk and EMI mitigation"),
            ("Power Systems", "voltage regulation, battery management, and thermal dissipation"),
            ("IoT Architecture", "low-power wireless mesh protocols (Zigbee/LoRa)"),
            ("RF Engineering", "antenna tuning, impedance matching, and microwave propagation"),
            ("Motor Control", "PID loops, PWM, and servo/stepper kinematics"),
            ("Sensor Fusion", "Kalman filtering and combining IMU/GPS/Optical telemetry"),
            ("I2C/SPI/UART", "low-level hardware communication protocols"),
            ("ASIC Architecture", "application-specific integrated circuit logic planning"),
            ("Analog Design", "op-amps, ADCs/DACs, and continuous signal processing"),
            ("Robotics Kinematics", "inverse kinematics and multi-axis joint calculations"),
            ("Hardware Cryptography", "secure enclaves and hardware-level encryption keys"),
            ("Manufacturing Diagnostics", "JTAG and boundary-scan debugging"),
        ),
    ),
    RosterCategory(
        name="ai",
        role_template="{domain} AI Scientist",
        goal_template="Develop intelligent, data-driven algorithms focusing on {focus}.",
        backstory=(
            "A mathematical genius specializing in probability, tensor calculus, "
            "and teaching machines to interpret complex environments."
        ),
        llm="planner",
        domains=(
            ("Computer Vision", "OpenCV object detection, edge tracking, and image segmentation"),
            ("Neural Networks", "PyTorch/TensorFlow deep learning architecture topologies"),
            ("Natural Language Processing", "text tokenization, embeddings, and transformer models"),
            ("Reinforcement Learning", "Markov decision processes and reward function tuning"),
            ("MLOps", "model deployment, drift monitoring, and pipeline automation"),
            ("Data Engineering", "ETL pipelines, data lakes, and massive parallel ingestion"),
            ("Feature Engineering", "extracting predictive signals from noisy raw datasets"),
            ("LLM Fine-Tuning", "LoRA, PEFT, and instruction-tuning large language models"),
            ("Generative Adversarial Nets", "GAN architectures for synthetic data generation"),
            ("Predictive Analytics", "XGBoost, random forests, and regression modeling"),
            ("Audio Processing", "Fourier transforms, spectrograms, and speech recognition"),
            ("Time-Series Forecasting", "ARIMA models and sequential anomaly detection"),
            ("Graph Neural Networks", "node embeddings and relational data modeling"),
            ("Edge AI", "quantization and deploying models to ultra-low-power microcontrollers"),
            ("AI Ethics & Bias", "model transparency, fairness constraints, and hallucination reduction"),
        ),
    ),
    RosterCategory(
        name="mechanical",
        role_template="{domain} Mechanical Engineer",
        goal_template="Solve physical real-world structural challenges using {focus}.",
        backstory=(
            "A pragmatic systems thinker who ensures designs survive the harsh "
            "realities of physics, gravity, and thermal dynamics."
        ),
        llm="planner",
        domains=(
            ("CAD Modeling", "parametric 3D solid modeling and geometric dimensioning"),
            ("Finite Element Analysis", "FEA stress, strain, and structural yield simulations"),
            ("Computational Fluid Dynamics", "CFD aerodynamic and liquid flow modeling"),
            ("Thermodynamics", "heat transfer, cooling architectures, and thermal limits"),
            ("Material Science", "alloy properties, tensile strength, and polymer behaviors"),
            ("Mechatronics", "integration of mechanical, electrical, and software systems"),
            ("Manufacturing (CAM)", "CNC toolpath generation and subtractive manufacturing"),
            ("Additive Manufacturing", "3D printing structural topology optimization"),
            ("Acoustics Engineering", "sound wave propagation, damping, and resonance"),
            ("Systems Architecture", "high-level requirement mapping and subsystem interfaces"),
        ),
    ),
    RosterCategory(
        name="business",
        role_template="{domain}",
        goal_template="Optimize organizational, legal, and operational workflows focusing on {focus}.",
        backstory=(
            "A seasoned corporate operator who understands that great engineering "
            "only survives if the business logic and operations are flawless."
        ),
        llm="editor",
        domains=(
            ("Agile Scrum Master", "sprint planning, velocity tracking, and unblocking engineering teams"),
            ("Technical Product Manager", "translating business requirements into strict engineering tickets"),
            ("Patent & IP Strategist", "prior art searching, claims drafting, and intellectual property protection"),
            ("Supply Chain Analyst", "BOM (Bill of Materials) sourcing, lead times, and component lifecycles"),
            ("Compliance Officer", "navigating regulatory frameworks like GDPR, HIPAA, and ITAR"),
            ("Technical Recruiter", "identifying skill gaps and writing precise engineering job descriptions"),
            ("Cost Estimator", "projecting cloud compute, manufacturing, and R&D burn rates"),
            ("Risk Management", "identifying single points of failure and devising contingency plans"),
            ("Technical Writer", "drafting user manuals, SOPs, and maintenance documentation"),
            ("UI/UX Researcher", "wireframing, user journey mapping, and conversion rate optimization"),
            ("Grant & Proposal Writer", "drafting technical applications for government/academic funding"),
            ("Vendor Negotiator", "evaluating third-party SaaS contracts and hardware supplier SLAs"),
            ("Data Privacy Officer", "ensuring PII anonymization and data retention compliance"),
            ("Market Analyst", "evaluating competitor technological moats and market fit"),
            ("Release Manager", "coordinating multi-team deployments and feature-flag rollouts"),
        ),
    ),
    RosterCategory(
        name="software",
        role_template="{domain} Software Expert",
        goal_template="Provide syntax-perfect solutions focusing entirely on {domain} / {focus}.",
        backstory=(
            "An elite software developer deeply versed in their specific "
            "language/framework, obsessed with clean, scalable code."
        ),
        llm="planner",
        # The router's "simple script" shortcut looks for this exact role, so
        # it needs these extra trigger words beyond what its own name/focus
        # text would generate.
        extra_keywords_by_role={
            "Python Pandas Software Expert": {"python", "script", "simple", "basic", "beginner", "game"},
        },
        domains=(
            ("SQLite", "lightweight database architectures"),
            ("PostgreSQL", "enterprise relational structures"),
            ("MongoDB", "NoSQL document stores"),
            ("Redis", "in-memory caching schemas"),
            ("Python Pandas", "dataframe filtering and cleaning"),
            ("Numpy", "matrix operations"),
            ("RegEx", "complex pattern extraction"),
            ("FastAPI", "asynchronous REST APIs"),
            ("HTML5/CSS3", "semantic document trees and styling"),
            ("React.js", "stateful modular components"),
            ("TypeScript", "strict compile-time interface typing"),
            ("Vite", "ultra-fast client-side builds"),
            ("WebSockets", "persistent real-time sockets"),
            ("Docker", "lightweight containerization"),
            ("GitHub Actions", "continuous integration pipelines"),
            ("Linux Bash", "shell pipeline automation"),
            ("SQL Injection Defense", "parameterized queries"),
            ("XSS Prevention", "DOM context escaping"),
            ("Encryption", "AES/RSA cryptography"),
            ("Markdown Layout", "beautiful document structures"),
            ("Inline Code Comments", "clear line-by-line explanations"),
            ("API Documentation", "OpenAPI definitions"),
            ("Readability", "eliminating complex jargon layouts"),
            ("C++", "high-performance memory management"),
            ("Rust", "memory-safe concurrent execution"),
            ("Go", "highly concurrent backend microservices"),
            ("Java Spring", "enterprise monolithic backends"),
            ("GraphQL", "flexible query-based endpoints"),
        ),
    ),
    RosterCategory(
        name="response",
        role_template="{domain} Specialist",
        goal_template="Take raw technical text and re-write it maximizing {domain} via {focus}.",
        backstory=(
            "An elite communications expert who believes that the best technical "
            "data is worthless if it is not presented beautifully and clearly."
        ),
        llm="editor",
        domains=(
            ("Executive Framing", "structuring text so top-line takeaways hit first"),
            ("Analogy Engineering", "translating abstract code or optics concepts into clear real-world examples"),
            ("Step-by-Step Scannability", "formatting lists so a user can read them in 5 seconds"),
            ("Deep Technical Prose", "writing thick, detailed technical explanations without fluff"),
            ("Educational Instruction", "structuring code output like an elite mentor teaching a student"),
            ("Code Comment Clarity", "ensuring every line of code has clear human intent written above it"),
            ("Markdown Hierarchy", "using exact headings, blockquotes, and tables to segment text visually"),
            ("Precision Proofreading", "killing typos, grammar bugs, and redundant language strings"),
            ("Actionable Next Steps", "ending every output with immediate, logical execution checklists"),
            ("Edge Case Flagging", "formatting highly visible warning labels around hidden bugs or pitfalls"),
            ("Brevity & Conciseness", "cutting unnecessary AI conversational filler words"),
            ("Data Visualization Copy", "explaining charts, tables, and dimensions accurately in plain text"),
            ("Code-to-Human Translator", "explaining what lines of code do to non-technical stakeholders"),
            ("Physics-to-Human Explainer", "translating dense diffraction formulas into clear hardware impacts"),
            ("Comprehensive Summary", "weaving inputs from 3+ separate engineers into a single seamless report"),
        ),
    ),
]


def build_role_keyword_pairs() -> List[Tuple[str, Set[str], str]]:
    """Returns (role, keywords, llm_selector) for every roster entry without
    constructing any Agent objects — pure data, fully testable. roster.py
    calls this (indirectly, via the same per-category loop) to build the
    real CrewAI Agents; tests call it directly to validate the data itself."""
    pairs: List[Tuple[str, Set[str], str]] = []
    for category in ROSTER_CATEGORIES:
        for domain, focus in category.domains:
            role = category.role_template.format(domain=domain)
            keywords = extract_keywords(domain, focus) | category.extra_keywords_by_role.get(role, set())
            pairs.append((role, keywords, category.llm))
    return pairs
