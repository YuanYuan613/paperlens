"""Pluggable multi-domain analysis profiles & rule engine.

Instead of forcing every paper (AI, Numerical Analysis, Statistics, Philosophy, Climate,
Hospital Evacuation) through one evacuation-only regex rubric, PaperLens routes each
paper to the best-matching domain profile (or runs an explicit profile on demand).
Each profile defines:
  - domain routing keywords / domain_tag patterns
  - method taxonomy (multi-label + primary method)
  - domain-appropriate validation / evidence ladder (tier 0..4 with clear semantics)
  - primary outcome / endpoint taxonomy
  - theoretical / disciplinary lens taxonomy
  - causal / experimental design signals
  - sensitivity / robustness / ablation rigor signals
  - domain-specific limitation taxonomy
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Rule:
    label: str
    pattern: str
    weight: float = 1.0
    scope: str = "method"  # "method" | "body" | "title" | "results" | "limitations"

    def compiled(self) -> re.Pattern[str]:
        return re.compile(self.pattern, re.I)


@dataclass(frozen=True)
class ValidationTierRule:
    tier: int
    label: str
    pattern: str
    scope: str = "method"


@dataclass(frozen=True)
class DomainProfile:
    profile_id: str
    display_name: str
    description: str
    domain_tags: tuple[str, ...]
    journal_group_hints: tuple[str, ...]
    keyword_hints: tuple[str, ...]
    method_rules: tuple[Rule, ...]
    validation_ladder: tuple[ValidationTierRule, ...]
    outcome_rules: tuple[Rule, ...]
    theory_rules: tuple[Rule, ...]
    design_rules: tuple[Rule, ...]
    rigor_rules: tuple[Rule, ...]
    limitation_rules: tuple[Rule, ...]
    default_method: str = "Analytical / Conceptual Study"
    default_outcome: str = "General Analytical / Domain Metric"
    default_validation_label: str = "Conceptual / Argumentative Only"


# Shared cross-cutting limitation patterns merged with profile-specific ones
COMMON_LIMITATION_RULES: tuple[Rule, ...] = (
    Rule("no_real_world_validation", r"\b(lack of (?:real|empirical|field|clinical)|no (?:field|real[- ]world|empirical) (?:data|validation|experiments?)|not validated against real|future (?:work|research).{0,60}(?:validate|empirical|field|real[- ]world))\b", scope="limitations"),
    Rule("stylized_or_simplified_assumptions", r"\b(simplif(?:ied|ying) assumption|stylized|idealized|synthetic (?:data|scenario|layout|benchmark)|toy (?:model|example)|assumes? (?:homogene|constant|uniform|stationary|perfect))\b", scope="limitations"),
    Rule("small_sample_or_single_case", r"\b(small sample|limited (?:sample|dataset|number of cases|data)|single (?:case|site|hospital|city|dataset|benchmark)|only (?:one|a single|two) (?:building|hospital|city|dataset|scenario))\b", scope="limitations"),
    Rule("computational_cost_scalability", r"\b(computational(?:ly)? (?:expensive|cost|burden|complexity)|scalability|runtime overhead|memory constraint|training cost|inference (?:cost|latency))\b", scope="limitations"),
    Rule("generalizability_external_validity", r"\b(generalizab(?:le|ility)|external validity|transferability|domain shift|distribution shift|out[- ]of[- ]distribution|specific to (?:the|this|one)|may not (?:generalize|apply))\b", scope="limitations"),
    Rule("unmodeled_confounders_or_behavior", r"\b(unobserved confound|omitted variable|human behavior|panic|non[- ]compliance|cognitive bias|unmodeled|not (?:considered|modeled|captured|accounted for))\b", scope="limitations"),
    Rule("data_quality_or_missingness", r"\b(missing data|measurement error|reporting bias|self[- ]reported|noisy label|incomplete record|selection bias|uncertainty in (?:the )?(?:data|parameters))\b", scope="limitations"),
    Rule("future_extension_needed", r"\b(future (?:work|research|studies) (?:will|should|could|may)|beyond the scope of this|left for future|remains? (?:an open|challenging|to be))\b", scope="limitations"),
)


SAFETY_EVACUATION_PROFILE = DomainProfile(
    profile_id="safety_evacuation",
    display_name="Safety, Evacuation & Healthcare Operations",
    description="Crowd/pedestrian dynamics, building & hospital evacuation, fire safety, resilience engineering, and healthcare dispatch/operations.",
    domain_tags=(
        "evacuation_safety",
        "hospital_ops",
        "assisted_evacuation",
        "crowd_simulation",
        "evacuation_wheelchair_empirical",
        "broad_safety_and_nature",
        "classic_safety_theory",
    ),
    journal_group_hints=(
        "safety science",
        "hospital ops",
        "wheelchair",
        "fire safety",
        "crowd dynamics",
        "evacuation",
    ),
    keyword_hints=(
        "evacuation", "evacuate", "egress", "pedestrian", "crowd dynamics", "fire safety",
        "wheelchair", "hospital ward", "hospital evacuation", "patient transfer", "emergency evacuation",
        "handover", "patient transport", "safety culture",
        "疏散", "撤离", "转运", "危重患者", "重症病人", "医院疏散", "院内转运", "病房", "担架", "救护车", "消防安全", "人群疏散",
    ),
    method_rules=(
        Rule("Review / Meta-analysis", r"\b(systematic review|scoping review|meta[- ]analysis|bibliometric|literature review|state[- ]of[- ]the[- ]art review)\b", 2.4, "title"),
        Rule("Controlled Pedestrian / Crowd Experiment", r"\b(controlled experiment|laboratory experiment|virtual reality|vr (?:experiment|study|environment)|human subjects? experiment|pedestrian experiment|single[- ]file experiment|bottleneck experiment|trajectory extraction)\b", 1.8, "method"),
        Rule("Field Drill / Observational Study", r"\b(evacuation drill|fire drill|field observation|hospital drill|unannounced drill|actual evacuation|in[- ]situ measurement|video (?:analysis|footage)|real[- ]world incident)\b", 1.8, "method"),
        Rule("Agent-Based / Cellular Automata Simulation", r"\b(agent[- ]based|cellular automat|floor field|social force|microscopic simulation|pathfinder|anylogic|netlogo|pedsim|discrete[- ]event simulation|pedestrian simulation|evacuation simulation|crowd simulation)\b", 1.6, "method"),
        Rule("Optimization / Operations Research / Scheduling", r"\b(mixed[- ]integer|milp|integer programming|routing optimization|dispatch(?:ing)?|scheduling|queueing|stochastic programming|robust optimization|resource allocation)\b", 1.4, "method"),
        Rule("Fire / Smoke / Hazard Physics Modeling", r"\b(fds|fire dynamics simulator|cfd|computational fluid dynamics|smoke propagation|aset|rset|toxicity|pyrosim|fire modeling)\b", 1.4, "method"),
        Rule("Statistical / Risk / Reliability Analysis", r"\b(bayesian network|fault tree|bow[- ]tie|reliability|survival analysis|regression|structural equation|survey|questionnaire|risk assessment|accident analysis|machine learning|deep learning|neural network)\b", 1.3, "method"),
        Rule("Safety Governance / Conceptual Framework", r"\b(resilience engineering|safety[- ]ii|stamp|stpa|fram|safety culture|safety climate|safety management|governance|regulatory framework|human factors|ergonomics|organizational resilience)\b", 1.2, "body"),
    ),
    validation_ladder=(
        ValidationTierRule(4, "L4: In-Situ Field Drill / Real Incident Calibration", r"\b(evacuation drill|fire drill|real[- ]world incident|hospital drill|validated against (?:real|field|actual) (?:evacuation|drill)|in[- ]situ observation|actual (?:evacuation|disaster|fire) data)\b", "method"),
        ValidationTierRule(3, "L3: Controlled Human / Lab Experiment or Primary Empirical Data", r"\b(controlled experiment|laboratory experiment|virtual reality|vr (?:experiment|research tool|study)|experimental trajectory|participants? (?:were recruited|completed)|survey of \d+|semi[- ]structured interview|empirical dataset|questionnaire.{0,40}(?:respondents?|participants?))\b", "method"),
        ValidationTierRule(2, "L2: Benchmark / Standard / Cross-Model Verification", r"\b(imo guideline|nist|sfpe|fundamental diagram|benchmark against|compared with (?:pathfinder|fds|empirical curve|published experiment|experimental data)|analytical verification|validated against.{0,40}(?:experiment|data|literature))\b", "method"),
        ValidationTierRule(1, "L1: Literature-Parameterized Simulation + Sensitivity Analysis", r"\b(parameter(?:s)? (?:were |are )?(?:taken|adopted|derived|calibrated) from (?:the )?literature|adopted from (?:studies|previous|existing)|based on (?:anonymized|published|historical)|monte carlo|sensitivity analysis|paired simulation|agent[- ]based|cellular automat|floor field|social force|evacuation simulation|simulation results|numerical simulation|ablation)\b", "method"),
    ),
    outcome_rules=(
        Rule("Evacuation Time / Flow / Bottleneck", r"\b(evacuation time|clearance time|rset|egress time|flow rate|bottleneck|congestion|queue length|delay)\b", 1.3, "body"),
        Rule("Equity / Vulnerable Group Delay / Allocation", r"\b(equity|fairness|gini|vulnerable|wheelchair|mobility[- ]impaired|assisted|priority|redistribution|tail risk)\b", 1.4, "body"),
        Rule("Hazard Exposure / ASET-RSET / Casualty", r"\b(aset|smoke|visibility|toxic|fed\b|fractional effective dose|casualt|fatality|injury|exposure)\b", 1.3, "body"),
        Rule("System Resilience / Reliability / Governance", r"\b(resilience|reliability|recovery|robustness|safety performance|compliance|near[- ]miss|incident rate)\b", 1.2, "body"),
    ),
    theory_rules=(
        Rule("Sociotechnical Systems / Resilience Engineering", r"\b(sociotechnical|resilience engineering|safety[- ]ii|stamp|stpa|fram|high[- ]reliability|normal accidents)\b", 1.3, "body"),
        Rule("Crowd Physics / Fundamental Diagram", r"\b(social force|fundamental diagram|self[- ]organization|lane formation|faster[- ]is[- ]slower|herding)\b", 1.3, "body"),
        Rule("Queueing / Scheduling / Dispatch Theory", r"\b(queueing|scheduling|dispatch|eligibility|handover|handoff|resource allocation|bottleneck)\b", 1.3, "body"),
        Rule("Behavioral / Protective Action Decision", r"\b(protective action|padm|pre[- ]evacuation|affiliation|social influence|wayfinding|risk perception)\b", 1.2, "body"),
    ),
    design_rules=(
        Rule("Paired / Common Random Numbers (CRN)", r"\b(common random numbers|paired simulation|paired comparison|matched pair|counterfactual scenario)\b", 1.5, "method"),
        Rule("Factorial / Multi-Scenario Comparative", r"\b(factorial design|scenario analysis|comparative simulation|policy comparison|what[- ]if)\b", 1.1, "method"),
        Rule("Randomized / Controlled Trial", r"\b(randomized|randomised|control group|within[- ]subject|between[- ]subject)\b", 1.3, "method"),
        Rule("Observational / Cross-Sectional / Case Study", r"\b(case study|observational|cross[- ]sectional|retrospective|longitudinal)\b", 1.0, "method"),
    ),
    rigor_rules=(
        Rule("Global Sensitivity (Sobol / LHS / Morris / PRCC)", r"\b(sobol|latin hypercube|lhs|morris|prcc|global sensitivity)\b", 1.6, "body"),
        Rule("Multi-Seed Monte Carlo + Uncertainty Intervals", r"\b(monte carlo|replications?|random seeds?|confidence interval|bootstrap|quantile|percentile)\b", 1.3, "body"),
        Rule("One-at-a-Time (OAT) / Parametric Sweep", r"\b(sensitivity analysis|parameter sweep|perturbation|robustness check|varying the)\b", 1.0, "body"),
    ),
    limitation_rules=COMMON_LIMITATION_RULES + (
        Rule("no_fire_smoke_hazard_coupling", r"\b(fire dynamics|smoke|toxicity|heat|hazard (?:not|was not) (?:modeled|included|coupled)|without (?:fire|smoke))\b", scope="limitations"),
        Rule("single_or_stylized_building_layout", r"\b(stylized|archetype|single (?:building|floor|ward|layout)|generic layout|hypothetical building)\b", scope="limitations"),
        Rule("simplified_equipment_or_clinical_constraints", r"\b(medical equipment|clinical condition|oxygen|stretcher|two[- ]person lift|staff fatigue|training)\b", scope="limitations"),
    ),
    default_method="Safety Analysis / Conceptual Model",
    default_outcome="Safety Performance / Risk Profile",
    default_validation_label="L0: Conceptual / Review / No Empirical Validation",
)


AI_CS_SYSTEMS_PROFILE = DomainProfile(
    profile_id="ai_cs_systems",
    display_name="AI, Machine Learning, Multi-Agent & Computer Systems",
    description="Foundation models, reasoning, LLM agents, multi-agent planning, robotics, software engineering, and distributed/data systems.",
    domain_tags=(
        "foundation_reasoning",
        "ai_agents",
        "multiagent_planning",
        "multimodal_robotics",
        "systems_data",
        "software_evaluation",
        "ai_cs_surveys",
        "simulation_twin",
        "inference_sci_computing",
    ),
    journal_group_hints=(
        "foundation",
        "agent",
        "systems",
        "software",
        "robotics",
        "machine learning",
        "artificial intelligence",
    ),
    keyword_hints=(
        "large language model", "llm", "transformer", "reinforcement learning", "multi-agent",
        "artificial intelligence", "machine learning", "deep learning",
        "benchmark", "ablation", "neural network", "distributed system", "digital twin", "robotics",
        "人工智能", "机器学习", "深度学习", "大语言模型", "大模型", "强化学习", "神经网络", "多智能体", "计算机视觉", "分布式系统",
    ),
    method_rules=(
        Rule("Survey / Taxonomy / Position Paper", r"\b(survey|taxonomy|comprehensive review|systematic literature review|position paper|roadmap)\b", 2.8, "title"),
        Rule("Foundation Model / LLM Reasoning & Alignment", r"\b(large language model|llm|chain[- ]of[- ]thought|rlhf|grpo|ppo|instruction tuning|fine[- ]tuning|reasoning model|alignment)\b", 1.6, "method"),
        Rule("Multi-Agent / Planning / RL System", r"\b(multi[- ]agent|marl|reinforcement learning|markov decision process|pomdp|mcts|planner|tool[- ]use|agentic)\b", 1.5, "method"),
        Rule("Deep Learning / Multimodal / Robotics", r"\b(vision[- ]language|multimodal|diffusion|transformer|robotics|manipulation|embodied|sim[- ]to[- ]real)\b", 1.4, "method"),
        Rule("Systems / Architecture / Data Engineering", r"\b(distributed system|scheduler|kernel|latency|throughput|compiler|database|query engine|gpu|kv cache|serving system)\b", 1.5, "method"),
        Rule("Benchmark / Evaluation Harness", r"\b(benchmark|evaluation suite|leaderboard|dataset|red[- ]teaming|safety evaluation|metric)\b", 1.4, "title"),
        Rule("Digital Twin / High-Fidelity Simulation", r"\b(digital twin|co[- ]simulation|cyber[- ]physical|physics engine|simulator)\b", 1.3, "method"),
    ),
    validation_ladder=(
        ValidationTierRule(4, "L4: Production Deployment / Live System or Real-Robot Evaluation", r"\b(production (?:deployment|traffic|cluster|workload)|real[- ]world robot|physical robot|deployed in production|live A/B test)\b", "method"),
        ValidationTierRule(3, "L3: Multi-Benchmark Empirical Evaluation + Ablations", r"\b(ablation stud|outperforms|state[- ]of[- ]the[- ]art|baselines? across|evaluated on \d+ benchmarks?|pass@\d|mmlu|gsm8k|aime|math[- ]500|swe[- ]bench|humaneval|gpqa|imagenet|benchmark results)\b", "results"),
        ValidationTierRule(2, "L2: Single-Benchmark / Controlled Simulator / Synthetic Evaluation", r"\b(evaluated on|benchmark|synthetic (?:task|dataset|workload)|simulation environment|microbenchmark|experimental results|extensive experiments)\b", "method"),
        ValidationTierRule(1, "L1: Prototype / Case Demonstration / Theoretical Analysis", r"\b(proof of concept|prototype|case study|qualitative example|theorem|complexity bound)\b", "method"),
    ),
    outcome_rules=(
        Rule("Task Accuracy / Reasoning / Pass@k", r"\b(accuracy|f1|pass@\d|exact match|success rate|bleu|rouge|win rate|reward|benchmark score)\b", 1.4, "results"),
        Rule("Latency / Throughput / Compute Efficiency", r"\b(latency|throughput|flops|memory footprint|speedup|tokens per second|scaling law|cost reduction)\b", 1.4, "results"),
        Rule("Safety / Alignment / Robustness / Hallucination", r"\b(hallucination|jailbreak|safety|alignment|robustness|calibration|adversarial|bias|fairness)\b", 1.3, "body"),
        Rule("Coordination / Planning / Sample Efficiency", r"\b(sample efficiency|regret|convergence|coordination|makespan|collision rate)\b", 1.2, "results"),
    ),
    theory_rules=(
        Rule("Statistical Learning / Scaling / Information Theory", r"\b(generalization bound|scaling law|pac[- ]bayes|information bottleneck|kl divergence|convergence rate)\b", 1.3, "body"),
        Rule("Game Theory / Mechanism Design / MDP", r"\b(nash equilibrium|markov decision|pomdp|game theory|mechanism design|regret bound|bellman)\b", 1.3, "body"),
        Rule("Systems Performance / Queueing / Concurrency", r"\b(queueing|scheduling|consistency|fault tolerance|distributed consensus|memory hierarchy)\b", 1.2, "body"),
        Rule("Software Engineering / Verification / Formal Methods", r"\b(formal verification|model checking|static analysis|specification|testing|program synthesis)\b", 1.2, "body"),
    ),
    design_rules=(
        Rule("Controlled Baseline + Ablation Study", r"\b(ablation|compared against|baseline|controlled comparison)\b", 1.4, "results"),
        Rule("Scaling / Compute-Matched Experiment", r"\b(scaling|iso[- ]flop|compute[- ]matched|parameter sweep|hyperparameter)\b", 1.3, "results"),
        Rule("Human Evaluation / User Study", r"\b(human evaluation|annotator|user study|inter[- ]annotator|likert)\b", 1.2, "results"),
        Rule("Formal Proof / Theoretical Analysis", r"\b(theorem|lemma|proposition|proof|asymptotic)\b", 1.1, "body"),
    ),
    rigor_rules=(
        Rule("Multi-Seed / Statistical Significance / Error Bars", r"\b(multiple seeds|random seeds|standard deviation|confidence interval|p[- ]value|bootstrap|paired t[- ]test)\b", 1.5, "results"),
        Rule("Systematic Ablation & Hyperparameter Sensitivity", r"\b(ablation|sensitivity analysis|hyperparameter|robustness to)\b", 1.3, "results"),
        Rule("Qualitative / Single-Run Evaluation", r"\b(case study|qualitative|example output)\b", 0.8, "results"),
    ),
    limitation_rules=COMMON_LIMITATION_RULES + (
        Rule("benchmark_contamination_or_eval_bias", r"\b(data contamination|benchmark saturation|llm[- ]as[- ]a[- ]judge|evaluation bias|prompt sensitivity)\b", scope="limitations"),
        Rule("hallucination_or_reliability_risk", r"\b(hallucinat|unreliable|failure mode|safety risk|misalignment|brittle)\b", scope="limitations"),
        Rule("closed_weights_or_api_dependency", r"\b(closed[- ]source|proprietary|api cost|black[- ]box model|reproducibility)\b", scope="limitations"),
    ),
    default_method="Computational / AI Methodology",
    default_outcome="Benchmark / System Performance",
    default_validation_label="L0: Position / Survey / Conceptual",
)


MATH_STAT_NUMERICAL_PROFILE = DomainProfile(
    profile_id="math_stat_numerical",
    display_name="Statistics, Numerical Analysis, Optimization & Control",
    description="Statistical modeling, causal inference, Bayesian/MCMC, PDE/ODE numerical schemes, scientific computing, operations research, and control theory.",
    domain_tags=(
        "statistical_modeling",
        "numerical_analysis",
        "mathematical_modeling",
        "operations_decision",
        "control_mas_its",
    ),
    journal_group_hints=(
        "statistical modeling",
        "numerical analysis",
        "control",
        "operations research",
        "scientific computing",
        "optimization",
    ),
    keyword_hints=(
        "estimator", "asymptotic", "bayesian", "finite element", "finite difference", "runge-kutta",
        "convergence rate", "lyapunov", "control barrier", "convex optimization", "milp", "pde",
        "optimization", "optimisation", "operations research", "integer programming",
        "最优化", "优化", "运筹学", "数学规划", "整数规划", "凸优化", "鲁棒优化", "随机规划", "数值计算", "偏微分方程", "贝叶斯", "控制理论",
    ),
    method_rules=(
        Rule("Review / Tutorial / Monograph", r"\b(review|survey|tutorial|primer|overview of)\b", 2.4, "title"),
        Rule("Bayesian / MCMC / Probabilistic Inference", r"\b(bayesian|mcmc|markov chain monte carlo|variational inference|posterior|hierarchical model|gaussian process|stan|hamiltonian monte carlo|likelihood)\b", 1.5, "method"),
        Rule("Causal Inference / Econometrics / Statistical Learning", r"\b(causal inference|propensity score|instrumental variable|difference[- ]in[- ]differences|double machine learning|conformal prediction|lasso|high[- ]dimensional|estimator|regression|hypothesis test|nonparametric|semiparametric|time series|bootstrap|supervised learning)\b", 1.5, "method"),
        Rule("PDE/ODE Numerical Discretization (FEM/FVM/FDM/Spectral)", r"\b(finite element|finite volume|finite difference|discontinuous galerkin|spectral method|runge[- ]kutta|crank[- ]nicolson|time integration|stiff|partial differential equation|pde|ode|mesh|quadrature)\b", 1.6, "method"),
        Rule("Numerical Linear Algebra / Preconditioning / Solvers", r"\b(krylov|gmres|conjugate gradient|preconditioner|multigrid|low[- ]rank|svd|eigenvalue|sparse (?:solver|matrix)|tensor|matrix factorization)\b", 1.5, "method"),
        Rule("Control Theory / Stability / Multi-Agent Control", r"\b(lyapunov|control barrier|model predictive control|mpc|consensus|formation control|h[- ]infinity|feedback control|kalman filter|autonomous (?:driving|vehicle)|trajectory tracking|multi[- ]agent system|switched system|nonlinear system)\b", 1.6, "method"),
        Rule("Optimization / Operations Research / Scheduling", r"\b(mixed[- ]integer|milp|convex optimization|stochastic programming|distributionally robust|column generation|branch[- ]and[- ]bound|vehicle routing|gradient descent|admm|proximal|linear programming|integer programming|scheduling|game theory|nash equilibrium)\b", 1.5, "method"),
        Rule("SciML / PINNs / Surrogate & Reduced-Order Modeling", r"\b(physics[- ]informed|pinn|neural operator|reduced[- ]order|pod\b|surrogate model|polynomial chaos|deep learning.{0,30}differential equation|scientific computing)\b", 1.5, "method"),
    ),
    validation_ladder=(
        ValidationTierRule(4, "L4: Rigorous Proof + Real-World Empirical / Engineering Application", r"\b((?:theorem|lemma|proof).{0,500}(?:real[- ]world|empirical data|clinical data|field data|case study)|(?:real[- ]world|empirical dataset).{0,500}(?:theorem|convergence proof|error bound))\b", "body"),
        ValidationTierRule(3, "L3: Formal Theoretical Proof + Numerical / Monte Carlo Verification", r"\b(theorem|lemma|proposition|error estimate|convergence rate|lyapunov).{0,900}(numerical experiment|numerical example|simulation study|monte carlo|benchmark problem|benchmark instance|test case|mesh refinement)\b", "body"),
        ValidationTierRule(2, "L2: Numerical Benchmark / Synthetic Simulation Verification", r"\b(numerical experiment|numerical example|simulation study|simulation results|monte carlo|order of accuracy|mesh refinement|convergence test|benchmark instances?|demonstrate.{0,40}(?:effectiveness|performance|accuracy)|solve.{0,30}(?:pde|differential equation)|empirical evaluation|black[- ]box.{0,30}models?)\b", "method"),
        ValidationTierRule(1, "L1: Pure Theoretical Proof / Analytical Derivation", r"\b(theorem|lemma|corollary|proposition|proof|a priori|a posteriori|asymptotic normality|convergence analysis)\b", "body"),
    ),
    outcome_rules=(
        Rule("Convergence Rate / Error Bound / Stability", r"\b(error estimate|error bound|order of accuracy|convergence rate|l2 error|stability|consistency|asymptotic)\b", 1.5, "body"),
        Rule("Statistical Estimation / Coverage / Power", r"\b(bias|variance|mse|rmse|coverage probability|type i error|statistical power|credible interval|crlb|identifiability)\b", 1.4, "body"),
        Rule("Optimality Gap / Objective / Runtime", r"\b(optimality gap|objective value|computational time|wall[- ]clock|speedup|pareto|regret)\b", 1.3, "results"),
        Rule("Control Tracking / Safety Invariance / Consensus", r"\b(tracking error|consensus|forward invariance|input[- ]to[- ]state stability|collision avoidance)\b", 1.3, "body"),
    ),
    theory_rules=(
        Rule("Asymptotic / Non-Asymptotic Statistical Theory", r"\b(asymptotic|minimax|cramer[- ]rao|fisher information|consistency|semiparametric|concentration inequality)\b", 1.4, "body"),
        Rule("Numerical Analysis / Functional Analysis", r"\b(sobolev|lax[- ]milgram|inf[- ]sup|galerkin|cfl condition|energy stability|spectral radius)\b", 1.4, "body"),
        Rule("Convex / Stochastic Optimization Theory", r"\b(duality|kkt|convex|wasserstein|ambiguity set|subgradient|bellman)\b", 1.3, "body"),
        Rule("Lyapunov / Nonlinear Control & Dynamical Systems", r"\b(lyapunov|control barrier function|invariant set|graph laplacian|hamilton[- ]jacobi|bifurcation)\b", 1.4, "body"),
    ),
    design_rules=(
        Rule("Theoretical Derivation + Simulation Study", r"\b(theorem|proposition).{0,600}(simulation|numerical)\b", 1.4, "body"),
        Rule("Monte Carlo / Factorial Simulation Study", r"\b(monte carlo|simulation study|synthetic data|replications)\b", 1.2, "method"),
        Rule("Real-Data Case Study / Benchmark Suite", r"\b(real data|case study|benchmark library|miplib|uci|empirical application)\b", 1.2, "results"),
        Rule("Pure Mathematical Proof", r"\b(proof|theorem|lemma|corollary)\b", 1.0, "body"),
    ),
    rigor_rules=(
        Rule("Mesh/Step Refinement & Convergence Order Verification", r"\b(mesh refinement|grid convergence|order of accuracy|log[- ]log|step size)\b", 1.5, "results"),
        Rule("Global Sensitivity / UQ / Coverage Check", r"\b(sobol|uncertainty quantification|bootstrap|coverage|sensitivity analysis|robustness)\b", 1.3, "results"),
        Rule("Parametric / Ablation Check", r"\b(ablation|varying|parameter study|stress test)\b", 1.0, "results"),
    ),
    limitation_rules=COMMON_LIMITATION_RULES + (
        Rule("regularity_or_identifiability_assumptions", r"\b(regularity condition|smoothness assumption|identifiability|collinearity|ill[- ]posed|convexity assumption)\b", scope="limitations"),
        Rule("curse_of_dimensionality", r"\b(curse of dimensionality|high[- ]dimensional|stiffness|mesh generation)\b", scope="limitations"),
    ),
    default_method="Mathematical / Statistical Formulation",
    default_outcome="Estimation / Convergence / Optimality",
    default_validation_label="L0: Expository / Conceptual / Review",
)


PHILOSOPHY_ETHICS_PROFILE = DomainProfile(
    profile_id="philosophy_ethics",
    display_name="Philosophy, Risk Ethics & Science Policy",
    description="Normative ethics, risk imposition, consent, distributive justice, epistemology, philosophy of science, and governance/policy.",
    domain_tags=(
        "philosophy_risk_ethics",
        "classic_philosophy_epistemology",
        "public_choice_behavior",
    ),
    journal_group_hints=(
        "philosophy",
        "ethics",
        "bioethics",
        "science policy",
    ),
    keyword_hints=(
        "ethics", "bioethics", "moral", "consent", "justice", "distributive justice", "epistemology",
        "precautionary", "risk imposition", "deontological", "contractualism", "normative", "fairness", "triage",
        "伦理", "道德", "分配正义", "知情同意", "生命伦理", "认识论", "哲学",
    ),
    method_rules=(
        Rule("Normative / Conceptual Ethical Analysis", r"\b(normative|moral (?:duty|obligation|permissibility|responsibility|status)|contractualism|consequentialism|deontolog|virtue ethics|rights[- ]based|thought experiment|justice|fairness|autonomy|dignity|equity|ethical (?:framework|principles?|implications?))\b", 1.6, "body"),
        Rule("Applied / Bioethics / Risk Governance Analysis", r"\b(bioethics|clinical ethics|triage|corridor care|informed consent|precautionary principle|risk governance|public health ethics|ai ethics|algorithmic fairness|accountability|transparency|trustworthy ai|scarce medical resources)\b", 1.6, "body"),
        Rule("Epistemology / Philosophy of Science & Modeling", r"\b(epistemolog|philosophy of science|inductive risk|scientific model|idealization|underdetermination|falsification|bayesian epistemology|scientific realism|causation|explanation|decision theory|rationality|knowledge)\b", 1.5, "body"),
        Rule("Empirical Ethics / Experimental Philosophy / Policy Survey", r"\b(survey|interview|focus group|experimental philosophy|vignette|qualitative study|thematic analysis|behavioral|experiment|public opinion)\b", 1.4, "method"),
        Rule("Literature Review / Legal-Regulatory Analysis", r"\b(systematic review|legal framework|statutory|regulation|guidance|policy analysis|code of ethics|human rights|constitutional|law|governance)\b", 1.3, "body"),
    ),
    validation_ladder=(
        ValidationTierRule(4, "L4: Primary Empirical Ethics / Stakeholder Study + Normative Synthesis", r"\b(semi[- ]structured interview|focus group|survey of \d+|empirical bioethics|vignette experiment)\b", "method"),
        ValidationTierRule(3, "L3: Real Institutional / Legal / Regulatory Case Analysis", r"\b(nhs|court ruling|statute|regulation|building code|hospital policy|case analysis|official inquiry|historical case)\b", "body"),
        ValidationTierRule(2, "L2: Structured Counterexample / Thought-Experiment & Objection-Reply", r"\b(thought experiment|counterexample|objection|reply to|contrast case|dilemma)\b", "body"),
        ValidationTierRule(1, "L1: Conceptual Clarification / Taxonomic Framework", r"\b(distinction between|conceptual framework|taxonomy|clarify|definition of|transparency by design|normative|ethical (?:framework|principles?|tools?)|reliability|trust in ai)\b", "body"),
    ),
    outcome_rules=(
        Rule("Permissibility / Rights / Consent Boundaries", r"\b(permissibility|consent|autonomy|rights|bystander|imposition of risk|legitimacy|accountability)\b", 1.5, "body"),
        Rule("Distributive Justice / Fairness / Triage Equity", r"\b(justice|fairness|priority|worst[- ]off|vulnerable|triage|allocation|inequality|equity)\b", 1.5, "body"),
        Rule("Epistemic Reliability / Inductive Risk / Justification", r"\b(inductive risk|justification|evidence|uncertainty|epistemic|transparency|trust)\b", 1.3, "body"),
        Rule("Policy / Institutional Governance Recommendations", r"\b(governance|policy|regulation|oversight|audit|institutional duty|standard of care)\b", 1.3, "body"),
    ),
    theory_rules=(
        Rule("Contractualism / Rights / Deontology", r"\b(scanlon|rawls|kant|contractualism|deontolog|rights|justifiability to each person)\b", 1.5, "body"),
        Rule("Consequentialism / Utilitarianism / Expected Utility", r"\b(utilitarian|consequentialis|expected utility|cost[- ]benefit|aggregation|prioritarian)\b", 1.4, "body"),
        Rule("Risk Ethics & Precautionary Principle", r"\b(risk imposition|hansson|frowe|precautionary|acceptable risk|catastrophic risk|moral hazard)\b", 1.5, "body"),
        Rule("Philosophy of Science & Inductive Risk", r"\b(popper|kuhn|lakatos|douglas|inductive risk|values in science|model idealization)\b", 1.4, "body"),
    ),
    design_rules=(
        Rule("Objection-Reply / Dialectical Argument", r"\b(objection|counterargument|response|dialectic|defend the thesis)\b", 1.3, "body"),
        Rule("Case-Based Normative Analysis", r"\b(case study|real[- ]world case|institutional example|clinical scenario)\b", 1.2, "body"),
        Rule("Empirical / Qualitative Design", r"\b(interview|survey|ethnograph|content analysis|grounded theory)\b", 1.3, "method"),
    ),
    rigor_rules=(
        Rule("Explicit Boundary Conditions & Scope Qualifications", r"\b(scope|boundary condition|does not imply|caveat|under the condition|prima facie|pro tanto)\b", 1.3, "body"),
        Rule("Multi-Framework Comparison", r"\b(compare|contrast|versus|rival account|alternative view)\b", 1.1, "body"),
    ),
    limitation_rules=COMMON_LIMITATION_RULES + (
        Rule("normative_scope_or_jurisdiction_limit", r"\b(jurisdiction|legal system|cultural context|scope of this paper|non[- ]ideal)\b", scope="limitations"),
    ),
    default_method="Normative / Conceptual Analysis",
    default_outcome="Ethical / Epistemic / Governance Principle",
    default_validation_label="L0: Commentary / Editorial / Short Note",
)


INTERDISCIPLINARY_SCIENCE_PROFILE = DomainProfile(
    profile_id="interdisciplinary_science",
    display_name="Interdisciplinary Earth, Urban, Energy & Complex Systems",
    description="Climate hazards, ecology, urban/spatial systems, energy, infrastructure, complex networks, and empirical natural/social sciences.",
    domain_tags=(
        "climate_hazards",
        "ecology_food",
        "complex_systems",
        "urban_spatial",
        "engineering_infrastructure",
        "energy_industry",
        "sports_culture",
        "research_articles",
    ),
    journal_group_hints=(
        "interdisciplinary",
        "nature",
        "science",
        "pnas",
    ),
    keyword_hints=(
        "climate", "urban", "network", "ecology", "energy", "infrastructure", "spatial", "complex system",
        "气候变化", "城市系统", "生态系统", "能源系统", "基础设施", "复杂网络", "空间分析",
    ),
    method_rules=(
        Rule("Review / Perspective / Synthesis", r"\b(review|perspective|synthesis|meta[- ]analysis|roadmap)\b", 1.8, "title"),
        Rule("Earth / Climate / Physical Process Modeling", r"\b(climate model|cmip|hydrological|atmospheric|coupled model|finite element|fluid dynamics|energy system model)\b", 1.5, "method"),
        Rule("Remote Sensing / Geospatial / Urban Analytics", r"\b(remote sensing|satellite|gis|spatial analysis|mobility data|gps|openstreetmap|land use|kriging)\b", 1.5, "method"),
        Rule("Complex Network / Dynamical Systems Modeling", r"\b(complex network|cascading failure|percolation|network topology|epidemic|dynamical system|phase transition|agent[- ]based)\b", 1.5, "method"),
        Rule("Empirical / Econometric / Statistical Modeling", r"\b(panel data|regression|causal|machine learning|random forest|deep learning|time series|bayesian|survival)\b", 1.3, "method"),
        Rule("Field / Laboratory / Observational Measurement", r"\b(field campaign|sampling|sensor|observational record|in[- ]situ|experiment)\b", 1.4, "method"),
    ),
    validation_ladder=(
        ValidationTierRule(4, "L4: Multi-Site Observational / Long-Term Empirical Validation", r"\b(validated against (?:observations|satellite|station|historical|empirical)|out[- ]of[- ]sample|multi[- ]site|global (?:dataset|spatially explicit|estimates)|observational record)\b", "results"),
        ValidationTierRule(3, "L3: Regional / Case-Specific Empirical Data Calibration", r"\b(calibrated (?:to|against|using)|historical data|case study of|empirical data from|cross[- ]validation|replicable|forecasting|real[- ]world (?:data|market|prices?))\b", "method"),
        ValidationTierRule(2, "L2: Cross-Model / Ensemble / Benchmark Comparison", r"\b(ensemble|model intercomparison|cmip|compared with (?:existing|baseline)|benchmark)\b", "method"),
        ValidationTierRule(1, "L1: Stylized Model / Scenario Projection + Sensitivity", r"\b(scenario|projection|stylized|sensitivity analysis|monte carlo|synthetic network)\b", "method"),
    ),
    outcome_rules=(
        Rule("Hazard / Resilience / Infrastructure Risk", r"\b(hazard|flood|heatwave|wildfire|resilience|cascading failure|vulnerability|damage|mortality)\b", 1.4, "body"),
        Rule("Spatial / Mobility / Urban Accessibility", r"\b(accessibility|mobility|commut|urban|spatial inequality|segregation|congestion)\b", 1.3, "body"),
        Rule("Sustainability / Emissions / Resource Efficiency", r"\b(emissions|carbon|renewable|energy efficiency|yield|biodiversity|sustainability)\b", 1.3, "body"),
        Rule("System Dynamics / Tipping Points / Scaling", r"\b(tipping point|phase transition|scaling|synchronization|bifurcation|emergence)\b", 1.3, "body"),
    ),
    theory_rules=(
        Rule("Complex Systems & Network Science", r"\b(complex system|network science|self[- ]organization|cascading|scale[- ]free|percolation)\b", 1.3, "body"),
        Rule("Socio-Ecological / Coupled Human-Natural Systems", r"\b(socio[- ]ecological|coupled human|adaptation|resilience|sustainability|planetary boundaries)\b", 1.3, "body"),
        Rule("Spatial / Urban & Regional Science", r"\b(central place|gravity model|spatial autocorrelation|agglomeration|urban scaling)\b", 1.2, "body"),
    ),
    design_rules=(
        Rule("Natural Experiment / Quasi-Experimental", r"\b(natural experiment|difference[- ]in[- ]differences|instrumental variable|event study|regression discontinuity)\b", 1.4, "method"),
        Rule("Multi-Scenario / Ensemble Projection", r"\b(ssp|rcp|scenario|ensemble|counterfactual)\b", 1.2, "method"),
        Rule("Longitudinal / Spatio-Temporal Panel", r"\b(longitudinal|spatio[- ]temporal|panel|time series|decadal)\b", 1.2, "method"),
    ),
    rigor_rules=(
        Rule("Ensemble / Uncertainty Quantification / Cross-Validation", r"\b(ensemble|uncertainty|cross[- ]validation|bootstrap|monte carlo|confidence interval)\b", 1.4, "results"),
        Rule("Sensitivity & Robustness Checks", r"\b(sensitivity|robustness|placebo|alternative specification)\b", 1.2, "results"),
    ),
    limitation_rules=COMMON_LIMITATION_RULES + (
        Rule("spatial_temporal_resolution_limit", r"\b(coarse resolution|spatial resolution|temporal resolution|downscaling|reanalysis uncertainty)\b", scope="limitations"),
    ),
    default_method="Empirical / Modeling Study",
    default_outcome="System / Environmental / Spatial Outcome",
    default_validation_label="L0: Perspective / Review / Conceptual",
)


PROFILES: dict[str, DomainProfile] = {
    p.profile_id: p
    for p in (
        SAFETY_EVACUATION_PROFILE,
        AI_CS_SYSTEMS_PROFILE,
        MATH_STAT_NUMERICAL_PROFILE,
        PHILOSOPHY_ETHICS_PROFILE,
        INTERDISCIPLINARY_SCIENCE_PROFILE,
    )
}


def load_profile_overrides(config_path: str | Path) -> dict[str, DomainProfile]:
    """Load optional external JSON config to extend routing hints or add custom profiles.

    Example JSON:
    {
      "extend": {
        "safety_evacuation": {
          "domain_tags": ["my_lab_evac"],
          "journal_group_hints": ["my custom group"],
          "keyword_hints": ["corridor care"]
        }
      }
    }
    """
    raw = json.loads(Path(config_path).read_text(encoding="utf-8"))
    active: dict[str, DomainProfile] = dict(PROFILES)

    for pid, patch in (raw.get("extend") or {}).items():
        if pid not in active or not isinstance(patch, dict):
            continue
        base = active[pid]
        active[pid] = replace(
            base,
            domain_tags=tuple(dict.fromkeys(base.domain_tags + tuple(str(x).lower() for x in patch.get("domain_tags", [])))),
            journal_group_hints=tuple(dict.fromkeys(base.journal_group_hints + tuple(str(x).lower() for x in patch.get("journal_group_hints", [])))),
            keyword_hints=tuple(dict.fromkeys(base.keyword_hints + tuple(str(x).lower() for x in patch.get("keyword_hints", [])))),
        )

    for item in (raw.get("profiles") or []):
        if not isinstance(item, dict) or not item.get("profile_id"):
            continue
        pid = str(item["profile_id"])
        active[pid] = DomainProfile(
            profile_id=pid,
            display_name=str(item.get("display_name") or pid),
            description=str(item.get("description") or ""),
            domain_tags=tuple(str(x).lower() for x in item.get("domain_tags", [])),
            journal_group_hints=tuple(str(x).lower() for x in item.get("journal_group_hints", [])),
            keyword_hints=tuple(str(x).lower() for x in item.get("keyword_hints", [])),
            method_rules=tuple(Rule(r["label"], r["pattern"], float(r.get("weight", 1.2)), str(r.get("scope", "method"))) for r in item.get("method_rules", [])),
            validation_ladder=tuple(ValidationTierRule(int(v["tier"]), v["label"], v["pattern"], str(v.get("scope", "method"))) for v in item.get("validation_ladder", [])),
            outcome_rules=tuple(Rule(r["label"], r["pattern"], float(r.get("weight", 1.2)), str(r.get("scope", "body"))) for r in item.get("outcome_rules", [])),
            theory_rules=tuple(Rule(r["label"], r["pattern"], float(r.get("weight", 1.2)), str(r.get("scope", "body"))) for r in item.get("theory_rules", [])),
            design_rules=tuple(Rule(r["label"], r["pattern"], float(r.get("weight", 1.2)), str(r.get("scope", "method"))) for r in item.get("design_rules", [])),
            rigor_rules=tuple(Rule(r["label"], r["pattern"], float(r.get("weight", 1.2)), str(r.get("scope", "body"))) for r in item.get("rigor_rules", [])),
            limitation_rules=COMMON_LIMITATION_RULES + tuple(Rule(r["label"], r["pattern"], float(r.get("weight", 1.0)), "limitations") for r in item.get("limitation_rules", [])),
            default_method=str(item.get("default_method") or "Analytical / Empirical Study"),
            default_outcome=str(item.get("default_outcome") or "Domain Metric"),
            default_validation_label=str(item.get("default_validation_label") or "L0: Conceptual / Unspecified"),
        )
    return active


def register_profile_overrides(config_path: str | Path) -> dict[str, DomainProfile]:
    """Load an external JSON profile config and update the active PROFILES registry."""
    updated = load_profile_overrides(config_path)
    PROFILES.clear()
    PROFILES.update(updated)
    return PROFILES


_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_GENERIC_ZH_HINTS = {"优化", "公平", "哲学", "伦理", "网络"}
_HEALTHCARE_ZH_RE = re.compile(r"医院|病房|患者|病人|重症|危重|医护|icu", re.I)
_EVAC_ZH_RE = re.compile(r"疏散|撤离|转运|转移|撤出|送出去|抬出去")


def _profile_keyword_score(prof: DomainProfile, blob: str) -> int:
    """Compute boundary-safe EN/ZH keyword routing score for a DomainProfile."""
    score = 0
    seen: set[str] = set()
    for raw_kw in prof.keyword_hints:
        kw = raw_kw.lower().strip()
        if not kw or kw in seen:
            continue
        seen.add(kw)
        if _CJK_CHAR_RE.search(kw):
            if kw in blob:
                score += 1 if kw in _GENERIC_ZH_HINTS else 2
        elif len(kw) <= 4 and kw.isalnum():
            if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", blob):
                score += 1
        else:
            if kw in blob:
                score += 1
    if prof.profile_id == "safety_evacuation" and _HEALTHCARE_ZH_RE.search(blob) and _EVAC_ZH_RE.search(blob):
        score += 3
    return score


def route_profile(
    domain_tag: str | None = None,
    journal_group: str | None = None,
    journal: str | None = None,
    title: str | None = None,
    abstract: str | None = None,
    *,
    profiles: dict[str, DomainProfile] | None = None,
) -> DomainProfile:
    """Deterministically route a paper or natural-language query to the best-matching domain profile."""
    active_profiles = profiles or PROFILES
    dt = (domain_tag or "").strip().lower()
    jg = (journal_group or "").strip().lower()
    jn = (journal or "").strip().lower()

    # 1. Exact domain_tag match — EXCEPT catch-all tags like 'broad_safety_and_nature'
    # which contain multidisciplinary Nature/Science/Ethics papers that should be routed
    # by content keywords first.
    catch_all_tags = {"broad_safety_and_nature", "research_articles"}
    if dt and dt not in catch_all_tags:
        for prof in active_profiles.values():
            if dt in prof.domain_tags:
                return prof

    # 2. Content keyword scoring over title + abstract for catch-all tags or untagged papers
    blob = f"{title or ''} {abstract or ''}".lower()
    if dt in catch_all_tags or not dt:
        best_prof = None
        best_score = 0
        for prof in active_profiles.values():
            score = _profile_keyword_score(prof, blob)
            if score > best_score:
                best_score = score
                best_prof = prof
        if best_prof is not None and best_score >= 2:
            return best_prof

    # 3. Journal group / journal substring match
    meta = f"{jg} {jn}"
    for prof in active_profiles.values():
        if any(h in meta for h in prof.journal_group_hints):
            return prof

    # 4. Fallback keyword scoring
    best_prof = active_profiles.get("interdisciplinary_science", INTERDISCIPLINARY_SCIENCE_PROFILE)
    best_score = 0
    for prof in active_profiles.values():
        score = _profile_keyword_score(prof, blob)
        if score > best_score:
            best_score = score
            best_prof = prof
    return best_prof
