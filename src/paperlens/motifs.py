"""L3 Structural Mechanism Motifs, Cross-Discipline Method Concepts & L4 Transfer Guardrails.

Zero-dependency (Python 3.10+ stdlib) structural fingerprinting layer that enables
PaperLens to discover mathematical and mechanistic analogies across disciplines
even when surface terminology has near-zero lexical overlap (e.g., hospital evacuation
vs. semiconductor blocking flowshop scheduling, OS aging scheduling, backpressure
routing, CVaR tail-risk control, or ecological network resilience).
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from .schema import has_table

MOTIF_REGISTRY_VERSION = "1.1"


@dataclass(frozen=True, slots=True)
class StructuralMotif:
    key: str
    label_en: str
    label_zh: str
    strong_patterns: tuple[str, ...]
    contextual_patterns: tuple[str, ...]
    relation_patterns: tuple[tuple[str, str], ...]  # (role_name, regex)
    target_mapping_hint: str
    adaptation_en: str
    adaptation_zh: str


RAW_MOTIFS: tuple[StructuralMotif, ...] = (
    StructuralMotif(
        key="constrained_capacity_blocking",
        label_en="Finite Capacity & Downstream Blocking",
        label_zh="有限容量与下游阻塞约束",
        strong_patterns=(
            r"\b(?:blocking\s+flow\s*shop|finite\s+(?:buffers?|capacit(?:y|ies)|storage|receiving\s+capacity|queues?)|bounded\s+(?:buffers?|queues?|capacity)|reordering\s+buffers?|buffer\s+blocking|capacity\s+bottleneck|downstream\s+(?:blocking|congestion|capacity\s+limit)|bed\s+blocking|queue\s+overflow)\b",
            r"(?:有限容量|有限缓冲|下游阻塞|床位阻塞|接收能力有限|有限接收容量|接收容量有限|容量有限|拥堵瓶颈|阻塞流水)",
            r"\b(?:server\s+blocking|starvation\s+and\s+blocking|capacity[- ]constrained|saturation\s+bottleneck|receiving\s+capacity|berth\s+allocation|dock\s+congestion)\b",
        ),
        contextual_patterns=(
            r"\b(?:bottleneck|congestion|capacity\s+limit|limited\s+(?:beds|staff|equipment|resources|ambulances|machines)|queueing|queuing|waiting\s+area|throughput\s+drop)\b",
            r"(?:人员有限|设备有限|运力不足|资源受限|排队拥堵|容量上限|人手不够|人手不足|人员紧缺|担架不够|设备不够|床位不够|床位满了|接收不过来|接不下|运不过来|没地方接收)",
        ),
        relation_patterns=(
            ("downstream_blocks_upstream", r"\b(?:cannot\s+(?:leave|depart|proceed|move)|must\s+wait|remains?\s+occupied|held\s+at|blocked\s+(?:by|until)).{0,85}(?:available|free|capacity|buffer|downstream|receiving|bed|space)\b"),
            ("capacity_limits_flow", r"\b(?:limited|finite|scarce|constrained).{0,50}(?:capacity|beds?|staff|ambulances?|buffers?|berths?|machines?).{0,60}(?:bottleneck|congestion|delay|queue|evacuat|transfer|schedul)\b"),
        ),
        target_mapping_hint="Finite machine/buffer/berth capacity ↔ finite staff, transport equipment, or receiving-ward capacity",
        adaptation_en="Model explicit finite receiving capacity and non-negligible handover/blocking delays.",
        adaptation_zh="需显式建模下游接收容量上限与交接阻塞时延，避免无限缓冲区假设。",
    ),
    StructuralMotif(
        key="priority_fairness_starvation",
        label_en="Priority Scheduling, Starvation & Equity",
        label_zh="优先级调度、饥饿防护与公平性",
        strong_patterns=(
            r"\b(?:priority\s+inversion|priority\s+aging|aging\s+(?:schedul\w*|policy|mechanism)|starvation[- ]free|max[- ]min\s+fair(?:ness)?|prioritarian(?:ism)?|leximin|envy[- ]free|fair\s+division|proportional\s+fairness|waiting[- ]time\s+caps?|triage\s+(?:priority|protocol)|equity[- ]efficiency\s+trade[- ]?off|group\s+fairness|fairness\s+constraints?)\b",
            r"(?:优先级反转|老化调度|优先级老化|防饥饿|最大最小公平|优先主义|公平性约束|危重分级|分诊优先|兼顾公平)",
            r"\b(?:weighted\s+fair\s+queueing|strict\s+priority\s+queue|vulnerable\s+(?:group|patient|population)s?.{0,40}(?:equity|fairness|disparity|access)|gini\s+(?:index|coefficient))\b",
        ),
        contextual_patterns=(
            r"\b(?:priority\s+(?:queue|class|level|rule)|triage|starvation|waiting\s+time\s+bound|critical\s+(?:\w+\s+)?patient)\b",
            r"\b(?:fairness|equity|disparity|vulnerable|equitable)\b",
            r"(?:公平性?|弱势群体|危重患者|低优先级|等待时间上限|谁先走|谁先救|先救重症|重症优先|别让轻症一直等|不让其他人等太久|不能只顾|不能落下|不能让人一直等)",
        ),
        relation_patterns=(
            ("priority_causes_starvation", r"\b(?:low[- ]priority|non[- ]critical|vulnerable|minor).{0,70}(?:starv|indefinite\s+wait|long\s+delay|neglect|disparit|unfair)\b"),
            ("equity_efficiency_tradeoff", r"\b(?:efficiency|throughput|total\s+time|makespan).{0,55}(?:fairness|equity|disparity|vulnerable|max[- ]min|prioritarian)\b"),
        ),
        target_mapping_hint="Low-priority job starvation & aging weights ↔ vulnerable/non-critical subgroup waiting bounds & triage equity",
        adaptation_en="Add maximum waiting-time bounds and subgroup equity metrics alongside mean efficiency.",
        adaptation_zh="在追求平均效率之外，需加入弱势/低优先级子群最大等待上限与公平性审计指标。",
    ),
    StructuralMotif(
        key="stochastic_tail_risk",
        label_en="Stochastic Tail Risk & Robust Uncertainty",
        label_zh="随机尾部风险与极端鲁棒优化",
        strong_patterns=(
            r"\b(?:conditional\s+value[- ]at[- ]risk|\bcvar\b|value[- ]at[- ]risk|distributionally\s+robust|chance[- ]constrain(?:ed|t)|worst[- ]case\s+(?:risk|delay|loss|scenario)|heavy[- ]tail(?:ed)?|extreme\s+value\s+theory|tail\s+(?:\w+\s+)?risk)\b",
            r"(?:条件风险价值|尾部风险|极端情景|分布鲁棒|机会约束|最坏情况|厚尾分布|极端延误|极端风险)",
            r"\b(?:minimax\s+regret|stochastic\s+programming|two[- ]stage\s+stochastic|risk[- ]averse\s+optimization|quantile\s+regression|95th\s+percentile|99th\s+percentile)\b",
        ),
        contextual_patterns=(
            r"\b(?:rare\s+event|extreme\s+(?:disaster|event|hazard|surge|tail|delay)|uncertainty\s+quantification|monte\s+carlo)\b",
            r"\b(?:stochastic\s+(?:service|arrival|demand|travel)\s+time|variance\s+of\s+delay|tail\s+delay|risk[- ]averse)\b",
            r"(?:极端灾害|随机服务时间|不确定性|罕见事件|鲁棒性|最糟糕的情况|最坏的时候|极少数严重延误|等得最久|极端情况下)",
        ),
        relation_patterns=(
            ("tail_over_mean", r"\b(?:tail\s+risk|cvar|worst[- ]case|extreme\s+event|95th|99th).{0,70}(?:mean|average|expected|minimis|minimiz|control|mitigat)\b"),
            ("stochastic_disruption", r"\b(?:stochastic|uncertain|random).{0,45}(?:service\s+time|demand|arrival|failure|duration|hazard)\b"),
        ),
        target_mapping_hint="Portfolio/system tail-loss CVaR ↔ extreme disaster delay/casualty tail-risk bounds",
        adaptation_en="Replace expected-value-only objectives with CVaR/quantile tail-risk bounds under stress scenarios.",
        adaptation_zh="将纯期望值目标升级为 CVaR/高分位数尾部风险约束，覆盖极端灾害长尾情景。",
    ),
    StructuralMotif(
        key="multi_stage_precedence_routing",
        label_en="Multi-Stage Precedence & Dynamic Backpressure Routing",
        label_zh="多阶段前后序约束与动态背压路由",
        strong_patterns=(
            r"\b(?:backpressure\s+(?:routing|control|algorithm)|flow\s*shop|job\s*shop|precedence\s+constraint|directed\s+acyclic\s+graph|\bdag\b\s+schedul|dynamic\s+rerouting|multi[- ]stage\s+(?:scheduling|routing|transfer|evacuation|workflow))\b",
            r"(?:背压路由|流水车间|作业车间|前后工序|先后约束|动态改道|多阶段转运|多阶段调度)",
            r"\b(?:handover\s+(?:protocol|delay|coordination)|pickup\s+and\s+delivery|vehicle\s+routing\s+with\s+time\s+windows|vrptw|max[- ]weight\s+scheduling|lyapunov\s+drift)\b",
        ),
        contextual_patterns=(
            r"\b(?:multi[- ]stage|sequential\s+task|routing\s+policy|path\s+selection|transfer\s+chain|staged\s+evacuation|corridor\s+congestion|dispatch\s+routing)\b",
            r"(?:多阶段|转运路径|动态路由|路径拥堵|交接流程|分批转运|先后顺序|中途交接|换条路|绕开拥堵)",
        ),
        relation_patterns=(
            ("downstream_guides_route", r"\b(?:downstream|queue\s+length|congestion|receiving).{0,70}(?:rerout|backpressure|redirect|route\s+selection|path\s+adjust|dispatch)\b"),
            ("precedence_sequence", r"\b(?:precedence|prerequisite|must\s+be\s+completed\s+before|sequential\s+stages?|handover).{0,60}(?:task|stage|transfer|operation|evacuat)\b"),
        ),
        target_mapping_hint="Packet/job multi-hop backpressure routing ↔ dynamic ward-to-exit/hospital transfer routing under congestion",
        adaptation_en="Validate acyclic routing safety, communication latency, and physical corridor/handover precedence.",
        adaptation_zh="需验证动态改道不会引发折返踩踏或违反临床准备与交接先后序。",
    ),
    StructuralMotif(
        key="multi_agent_coordination_game",
        label_en="Multi-Agent Coordination & Mechanism Design",
        label_zh="多智能体协同与博弈机制设计",
        strong_patterns=(
            r"\b(?:mechanism\s+design|incentive\s+compatib(?:le|ility)|multi[- ]agent\s+reinforcement\s+learning|\bmarl\b|cooperative\s+game|nash\s+equilibrium|stackelberg|combinatorial\s+auction|decentralized\s+coordination|bargaining\s+solution)\b",
            r"(?:机制设计|激励相容|多智能体强化学习|合作博弈|纳什均衡|分布式协同|多医院协同)",
            r"\b(?:shapley\s+value|coalition\s+formation|consensus\s+protocol|distributed\s+optimization|admm|multi[- ]actor\s+coordination)\b",
        ),
        contextual_patterns=(
            r"\b(?:multi[- ]agent|decentralized|inter[- ]organizational|multi[- ]hospital|cooperative\s+dispatch|resource\s+sharing|strategic\s+behavior|team\s+coordination)\b",
            r"(?:多主体协同|资源协调|分布式决策|多方协作|多家医院配合|跨院协调|互相支援|联合调度)",
        ),
        relation_patterns=(
            ("incentive_alignment", r"\b(?:incentive|mechanism|pricing|allocation\s+rule).{0,65}(?:coordinat|cooperat|sharing|truthful|align)\b"),
            ("agent_team_coord", r"\b(?:multi[- ]agent|agents?|teams?|hospitals?).{0,55}(?:coordinat|collaborat|joint\s+policy|decentralized)\b"),
        ),
        target_mapping_hint="Strategic multi-agent/auction coordination ↔ inter-hospital surge sharing & staff-team task allocation",
        adaptation_en="Replace monetary/strategic incentives with institutional governance, command authority, and safety rules.",
        adaptation_zh="需将市场/货币激励改造为应急指挥权限、跨院协议与生命安全约束下的协同机制。",
    ),
    StructuralMotif(
        key="network_resilience_cascading",
        label_en="Network Resilience & Cascading Failures",
        label_zh="复杂网络韧性与级联失效恢复",
        strong_patterns=(
            r"\b(?:cascading\s+failure|percolation\s+(?:threshold|theory)|ecological\s+network\s+resilience|interdependent\s+network|tipping\s+point|robustness\s+to\s+node\s+removal|recovery\s+trajectory|network\s+disruption)\b",
            r"(?:级联失效|渗流阈值|网络韧性|节点失效|相依网络|临界转变|系统恢复)",
            r"\b(?:critical\s+infrastructure\s+resilience|redundancy\s+allocation|graph\s+connectivity|failure\s+propagation|resilience\s+triangle|supply\s+network\s+disruption)\b",
        ),
        contextual_patterns=(
            r"\b(?:resilience|disruption|redundancy|node\s+failure|link\s+failure|recovery\s+time|fault\s+tolerance|network\s+topology)\b",
            r"(?:网络失效|冗余备份|故障传播|系统抗毁|恢复时间|连锁故障|一个坏了全堵|备用路线|故障后恢复)",
        ),
        relation_patterns=(
            ("failure_cascades", r"\b(?:failure|disruption|loss|outage).{0,60}(?:propagat|cascad|overload|spillover|collapse)\b"),
            ("topology_resilience", r"\b(?:redundanc|topology|connectivity|backup).{0,60}(?:resilien|recover|robust|surviv)\b"),
        ),
        target_mapping_hint="Ecological/power-grid cascading node failure ↔ hospital/corridor/roadway outage propagation & backup routing",
        adaptation_en="Couple topological connectivity metrics with physical flow capacity and recovery lead times.",
        adaptation_zh="需将拓扑连通性指标与真实物理运力容量及故障修复时间耦合校验。",
    ),
    StructuralMotif(
        key="causal_counterfactual_policy",
        label_en="Causal Inference & Counterfactual Policy Evaluation",
        label_zh="因果推断与反事实政策评估",
        strong_patterns=(
            r"\b(?:difference[- ]in[- ]differences|instrumental\s+variable|regression\s+discontinuity|synthetic\s+control|propensity\s+score|counterfactual\s+(?:analysis|evaluation|policy)|double\s+machine\s+learning|heterogeneous\s+treatment\s+effect|\bcate\b|\bate\b)\b",
            r"(?:双重差分|工具变量|断点回归|合成控制|倾向得分|反事实评估|异质性处理效应|因果推断)",
            r"\b(?:randomized\s+controlled\s+trial|natural\s+experiment|causal\s+graph|do[- ]calculus|confounding\s+bias|causal\s+identification)\b",
        ),
        contextual_patterns=(
            r"\b(?:causal\s+effect|treatment\s+effect|confounder|selection\s+bias|policy\s+intervention|quasi[- ]experiment|counterfactual)\b",
            r"(?:因果效应|混杂偏倚|准自然实验|政策干预|到底有没有用|政策实施前后|排除其他因素|真实政策效果)",
        ),
        relation_patterns=(
            ("causal_id", r"\b(?:identif(?:y|ication)|estimat).{0,50}(?:causal\s+effect|treatment\s+effect|counterfactual).{0,60}(?:confound|control|instrument|match|experiment)\b"),
        ),
        target_mapping_hint="Observational econometric causal ID ↔ isolating true intervention gain from confounding baseline differences",
        adaptation_en="Verify ignorability/parallel-trends assumptions and check for spillover/SUTVA violations in networked settings.",
        adaptation_zh="需核查平行趋势/无混杂假设，并注意拥堵网络中的个体间溢出效应（违背 SUTVA）。",
    ),
    StructuralMotif(
        key="nonstationary_adaptive_control",
        label_en="Nonstationary Dynamics & Adaptive Feedback Control",
        label_zh="非平稳演化与自适应反馈控制",
        strong_patterns=(
            r"\b(?:model\s+predictive\s+control|\bmpc\b|receding\s+horizon|online\s+(?:learning|optimization|scheduling)|elastic\s+(?:scaling|resource\s+allocation|provisioning)|regime\s+shift|distribution\s+shift|adaptive\s+control|lyapunov\s+stability)\b",
            r"(?:模型预测控制|滚动时域|在线优化|弹性资源调度|状态漂移|自适应控制|反馈控制)",
            r"\b(?:contextual\s+bandit|non[- ]?stationary\s+environment|real[- ]time\s+feedback|closed[- ]loop\s+control|dynamic\s+reallocation)\b",
        ),
        contextual_patterns=(
            r"\b(?:adaptive\s+policy|dynamic\s+allocation|real[- ]time\s+dispatch|time[- ]varying|non[- ]?stationary|feedback\s+loop|elastic\s+capacity)\b",
            r"(?:动态分配|实时调度|弹性调度|时变需求|边走边调整|根据现场变化|临时改派|实时调整)",
        ),
        relation_patterns=(
            ("closed_loop_update", r"\b(?:real[- ]time|online|receding\s+horizon|feedback).{0,60}(?:update|re[- ]?allocat|adjust|re[- ]?optimiz|adapt)\b"),
        ),
        target_mapping_hint="Cloud elastic autoscaling / MPC receding horizon ↔ dynamic redeployment of staff and transport units as hazard evolves",
        adaptation_en="Constrain switching frequency, physical travel/setup lag, and provide deterministic safe fallback rules.",
        adaptation_zh="需考虑人员/设备重新调配的物理切换延迟、通信时滞，并预置确定性安全降级策略。",
    ),
    StructuralMotif(
        key="surrogate_multiscale_approximation",
        label_en="Surrogate Modeling & Multiscale Coupling",
        label_zh="代理降阶建模与多尺度耦合加速",
        strong_patterns=(
            r"\b(?:surrogate\s+model|metamodel|reduced[- ]order\s+model|\brom\b|gaussian\s+process\s+emulat|kriging|physics[- ]informed\s+neural|digital\s+twin|multiscale\s+(?:coupling|modeling|simulation)|variance\s+reduction|bayesian\s+optimization)\b",
            r"(?:代理模型|降阶模型|元模型|数字孪生|多尺度耦合|方差缩减|贝叶斯优化|物理信息神经网络)",
        ),
        contextual_patterns=(
            r"\b(?:emulation|fast\s+approximation|hybrid\s+simulation|co[- ]simulation|sensitivity\s+emulat|computational\s+speedup)\b",
            r"(?:混合仿真|多尺度仿真|计算加速|简化模型加速|快速替代模型|用小模型近似)",
        ),
        relation_patterns=(
            ("surrogate_accelerates", r"\b(?:surrogate|metamodel|reduced[- ]order|emulator).{0,65}(?:simulat|optimiz|approximat|speedup|real[- ]time)\b"),
        ),
        target_mapping_hint="Physics/CFD surrogate metamodel ↔ fast response-surface emulator of expensive agent-based/DES evacuation simulator",
        adaptation_en="Validate out-of-sample surrogate fidelity specifically in extreme corner scenarios, not just average cases.",
        adaptation_zh="需在极端灾害边界情景下做样本外保真度检验，避免代理模型在尾部失真。",
    ),
    StructuralMotif(
        key="human_in_loop_behavioral_compliance",
        label_en="Human-in-the-Loop Behavior & Bounded Compliance",
        label_zh="人因行为响应与有限依从性",
        strong_patterns=(
            r"\b(?:bounded\s+rationality|behavioral\s+(?:compliance|response|economics)|cognitive\s+load|risk\s+perception|human[- ]in[- ]the[- ]loop|panic\s+behavior|trust\s+in\s+automation|prospect\s+theory|non[- ]?compliance)\b",
            r"(?:有限理性|行为依从|认知负荷|风险感知|人在回路|恐慌行为|不服从|前景理论)",
        ),
        contextual_patterns=(
            r"\b(?:human\s+factors|decision\s+fatigue|evacuee\s+behavior|compliance\s+rate|wayfinding|social\s+influence|behavioral\s+heterogeneity)\b",
            r"(?:人因工程|依从率|疏散行为|决策疲劳|不听指挥|不按指示|有人不配合|恐慌乱跑)",
        ),
        relation_patterns=(
            ("behavior_alters_outcome", r"\b(?:compliance|human\s+behavior|cognitive\s+load|risk\s+perception).{0,65}(?:delay|performance|effectiveness|safety|deviation)\b"),
        ),
        target_mapping_hint="Operator/user compliance & bounded rationality ↔ staff/patient response heterogeneity & instruction adherence",
        adaptation_en="Calibrate behavioral parameters against real drill/observational data and run compliance stress tests.",
        adaptation_zh="需结合真实演练或观测数据标定行为参数，并测试低依从率下的策略退化幅度。",
    ),
    StructuralMotif(
        key="measurement_observability_noise",
        label_en="Partial Observability & Sensor/Data Noise",
        label_zh="部分可观测与噪声状态估计",
        strong_patterns=(
            r"\b(?:partially\s+observable|\bpomdp\b|kalman\s+filter|particle\s+filter|state\s+estimation|sensor\s+noise|missing\s+(?:data|observations)|measurement\s+error|information\s+delay|imperfect\s+information)\b",
            r"(?:部分可观测|卡尔曼滤波|粒子滤波|状态估计|传感噪声|数据缺失|信息延迟|不完全信息)",
        ),
        contextual_patterns=(
            r"\b(?:observability|noisy\s+observation|reporting\s+lag|data\s+latency|uncertain\s+state|incomplete\s+information)\b",
            r"(?:可观测性|上报延迟|状态不确定|信息不全|消息滞后|上报不及时|看不到实时状态)",
        ),
        relation_patterns=(
            ("noisy_state_decision", r"\b(?:partial\s+observ|noisy|missing|delayed).{0,60}(?:state|information|data|observation).{0,55}(?:estimat|filter|decision|control|schedul)\b"),
        ),
        target_mapping_hint="Noisy sensor/POMDP state estimation ↔ delayed bed-count, staffing, or smoke/hazard status reporting",
        adaptation_en="Stress-test performance under communication dropouts, reporting lag, and stale occupancy estimates.",
        adaptation_zh="需在通信中断、床位上报滞后与观测噪声下检验算法鲁棒性。",
    ),
    StructuralMotif(
        key="ethical_governance_accountability",
        label_en="Hard Safety, Ethics & Accountability Constraints",
        label_zh="硬性安全、伦理与问责约束",
        strong_patterns=(
            r"\b(?:hard\s+safety\s+constraint|safe\s+reinforcement\s+learning|control\s+barrier\s+function|\bcbf\b|distributive\s+justice|algorithmic\s+accountability|ethical\s+governance|human\s+rights|non[- ]?negotiable\s+constraint|clinical\s+safety|patient\s+safety)\b",
            r"(?:硬安全约束|安全强化学习|控制障碍函数|分配正义|算法问责|伦理治理|患者安全|生命安全)",
        ),
        contextual_patterns=(
            r"\b(?:ethical|accountability|auditability|transparency|regulatory\s+compliance|safety\s+guarantee|irb|informed\s+consent|life[- ]safety)\b",
            r"(?:伦理约束|问责机制|可审计|安全红线|法规合规|不能牺牲患者安全|安全底线|必须保证安全|人工接管)",
        ),
        relation_patterns=(
            ("hard_safety_envelope", r"\b(?:hard\s+constraint|barrier\s+function|safety\s+guarantee|non[- ]?negotiable).{0,65}(?:violat|safety|ethic|life|patient|human)\b"),
        ),
        target_mapping_hint="Safe-control barrier / AI governance envelope ↔ non-negotiable clinical life-safety and ethical triage boundaries",
        adaptation_en="Enforce hard feasibility constraints (never soft penalties alone) and require auditable human override.",
        adaptation_zh="安全与伦理红线必须作为硬约束（而非软惩罚项）嵌入，并保留可审计的人工接管机制。",
    ),
)

MOTIF_BY_KEY: dict[str, StructuralMotif] = {m.key: m for m in RAW_MOTIFS}
MOTIF_KEYS: tuple[str, ...] = tuple(m.key for m in RAW_MOTIFS)

# Precompile regexes once at module import
_COMPILED_MOTIFS: dict[str, tuple[tuple[re.Pattern[str], ...], tuple[re.Pattern[str], ...], tuple[tuple[str, re.Pattern[str]], ...]]] = {
    m.key: (
        tuple(re.compile(p, re.I) for p in m.strong_patterns),
        tuple(re.compile(p, re.I) for p in m.contextual_patterns),
        tuple((role, re.compile(p, re.I)) for role, p in m.relation_patterns),
    )
    for m in RAW_MOTIFS
}

_MOTIF_NEG_PREFIX_RE = re.compile(
    r"(?:\b(?:no|not|never|without|ignores?|ignoring|lacks?|absent|free\s+of|unlimited|infinite|unconstrained)\s+(?:any\s+)?$|"
    r"(?:无|没有|忽略|不考虑|不涉及|无需)\s*$)",
    re.I,
)

# Canonical cross-discipline method concept map to prevent false gaps caused by profile-specific phrasing
METHOD_CONCEPT_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("agent_based_simulation", "Agent-Based / Cellular Automata Simulation", re.compile(r"agent[- ]based|cellular\s+automata|micro[- ]?simulat|pedestrian\s+simulat", re.I)),
    ("discrete_event_simulation", "Discrete-Event / Queueing Simulation", re.compile(r"discrete[- ]event|queueing|queuing|\bdes\b|simpy|arena\s+simulat", re.I)),
    ("optimization_scheduling", "Mathematical Optimization / Scheduling (MILP/Stochastic)", re.compile(r"optimization|milp|linear\s+programming|integer\s+programming|scheduling|flow\s*shop|routing|operations\s+research", re.I)),
    ("reinforcement_learning_control", "Reinforcement Learning / Adaptive Control", re.compile(r"reinforcement\s+learning|\brl\b|marl|model\s+predictive\s+control|\bmpc\b|dynamic\s+programming|control\s+theory", re.I)),
    ("deep_learning_ml", "Machine Learning / Deep Learning / Surrogate", re.compile(r"deep\s+learning|neural\s+network|machine\s+learning|transformer|llm|large\s+language|graph\s+neural|surrogate|gaussian\s+process", re.I)),
    ("network_graph_analysis", "Complex Network / Graph & Resilience Analysis", re.compile(r"complex\s+network|graph\s+theory|network\s+analysis|percolation|cascading|topolog", re.I)),
    ("causal_econometrics", "Causal Inference / Econometrics / Quasi-Experiment", re.compile(r"causal|econometric|difference[- ]in[- ]differences|instrumental|propensity|synthetic\s+control|quasi[- ]experiment", re.I)),
    ("bayesian_probabilistic", "Bayesian / Probabilistic / Risk & UQ Modeling", re.compile(r"bayesian|probabilistic|monte\s+carlo|stochastic|risk\s+assessment|cvar|reliability|uncertainty", re.I)),
    ("empirical_experiment_trial", "Field Drill / Clinical Trial / Controlled Experiment", re.compile(r"field\s+drill|clinical\s+trial|randomized|observational|empirical\s+study|laboratory\s+experiment|behavioral\s+experiment", re.I)),
    ("numerical_pde_physics", "Numerical PDE / CFD / Physics-Based Modeling", re.compile(r"finite\s+element|cfd|computational\s+fluid|pde|differential\s+equation|numerical\s+analysis|continuum", re.I)),
    ("game_theory_mechanism", "Game Theory / Mechanism Design", re.compile(r"game\s+theory|mechanism\s+design|auction|equilibrium|bargaining", re.I)),
    ("normative_governance_qual", "Normative / Ethical / Policy & Qualitative Analysis", re.compile(r"ethic|philosoph|normative|governance|qualitative|case\s+study|policy\s+analysis|legal|interview|survey", re.I)),
)


def canonicalize_method(method_primary: str | None, method_tags: list[str] | None = None, title: str = "") -> tuple[str, str]:
    """Map profile-specific method strings to a shared cross-discipline concept (concept_id, canonical_label).

    Checks `method_primary` first so an explicit primary method (e.g., "Reinforcement Learning")
    is never shadowed by a secondary word in the title (e.g., "routing").
    """
    primary_s = (method_primary or "").strip()
    if primary_s:
        for cid, label, pat in METHOD_CONCEPT_RULES:
            if pat.search(primary_s):
                return cid, label
    secondary = " ; ".join([" ".join(method_tags or []), title or ""])
    if secondary.strip():
        for cid, label, pat in METHOD_CONCEPT_RULES:
            if pat.search(secondary):
                return cid, label
    slug = re.sub(r"[^a-z0-9]+", "_", primary_s.lower()).strip("_") or "unspecified"
    return slug, primary_s or "Unspecified"


@dataclass(slots=True)
class MotifFingerprint:
    weights: dict[str, float]             # motif_key -> [0.0, 1.0] raw strength
    role_masks: dict[str, int]            # motif_key -> bitmask of relation roles
    roles: dict[str, tuple[str, ...]]     # motif_key -> matched role names
    matched_terms: dict[str, tuple[str, ...]]
    evidence: dict[str, str]              # motif_key -> short quoted snippet


def _snippet_around(text: str, start: int, end: int, radius: int = 75) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    s = re.sub(r"\s+", " ", text[lo:hi]).strip()
    return ("..." if lo > 0 else "") + s + ("..." if hi < len(text) else "")


def extract_structural_motifs(
    title: str,
    abstract: str = "",
    *,
    extra_text: str = "",
    collect_evidence: bool = True,
    is_query: bool = False,
) -> MotifFingerprint:
    """Extract L3 structural mechanism fingerprint from title + abstract (+ optional constraints/query)."""
    text = "\n".join(part for part in (title or "", abstract or "", extra_text or "") if part).strip()
    weights: dict[str, float] = {}
    role_masks: dict[str, int] = {}
    roles_out: dict[str, tuple[str, ...]] = {}
    terms_out: dict[str, tuple[str, ...]] = {}
    evidence_out: dict[str, str] = {}

    if not text:
        return MotifFingerprint(weights, role_masks, roles_out, terms_out, evidence_out)

    for key in MOTIF_KEYS:
        strong_pats, ctx_pats, rel_pats = _COMPILED_MOTIFS[key]
        s_hits = 0
        c_hits = 0
        b_hits = 0
        mask = 0
        matched_roles: list[str] = []
        terms: list[str] = []
        first_snip: str | None = None

        for pat in strong_pats:
            m = _first_unnegated_motif_match(pat, text)
            if m:
                s_hits += 1
                tok = m.group(0).strip()
                if tok and tok.lower() not in {t.lower() for t in terms}:
                    terms.append(tok[:60])
                if collect_evidence and first_snip is None:
                    first_snip = _snippet_around(text, m.start(), m.end())

        for pat in ctx_pats:
            m = _first_unnegated_motif_match(pat, text)
            if m:
                c_hits += 1
                tok = m.group(0).strip()
                if tok and tok.lower() not in {t.lower() for t in terms}:
                    terms.append(tok[:60])
                if collect_evidence and first_snip is None:
                    first_snip = _snippet_around(text, m.start(), m.end())

        for idx, (rname, pat) in enumerate(rel_pats):
            m = _first_unnegated_motif_match(pat, text)
            if m:
                b_hits += 1
                mask |= (1 << idx)
                matched_roles.append(rname)
                if collect_evidence and first_snip is None:
                    first_snip = _snippet_around(text, m.start(), m.end())

        # Short user queries may express a mechanism concisely with 1 contextual term;
        # full corpus papers require a strong pattern, a mechanistic relation, or >=2 contextual signals.
        min_ctx = 1 if is_query else 2
        if s_hits == 0 and b_hits == 0 and c_hits < min_ctx:
            continue

        raw_score = min(1.0, 0.65 * s_hits + (0.45 if is_query and c_hits == 1 and s_hits == 0 else 0.25 * c_hits) + 0.25 * b_hits)
        if raw_score >= 0.35:
            # Quantize identically to discovery_motifs posting table so live vs cached scoring matches exactly
            q_strength = max(1, min(255, int(round(raw_score * 255))))
            weights[key] = round(q_strength / 255.0, 4)
            role_masks[key] = mask
            if matched_roles:
                roles_out[key] = tuple(matched_roles)
            if terms:
                terms_out[key] = tuple(terms[:5])
            if first_snip:
                evidence_out[key] = first_snip

    return MotifFingerprint(weights, role_masks, roles_out, terms_out, evidence_out)


def _first_unnegated_motif_match(pat: re.Pattern[str], text: str) -> re.Match[str] | None:
    """Return the first match of `pat` in `text` not immediately preceded by a clause-local negation."""
    for m in pat.finditer(text):
        lo = max(0, m.start() - 48)
        left = text[lo : m.start()]
        # Truncate left context at clause boundary
        clause_split = re.split(r"[.;!?。；！？\n]", left)[-1]
        if _MOTIF_NEG_PREFIX_RE.search(clause_split):
            continue
        return m
    return None


def rebuild_discovery_motifs(
    conn: sqlite3.Connection,
    *,
    batch_size: int = 2000,
) -> dict[str, int]:
    """Populate `discovery_motifs` compact postings table using streaming SQLite cursors (bounded RAM).

    Deterministically selects one canonical analysis per paper and uses pre-override automatic
    validation tiers (when `paper_analysis_auto_values` exists) so historical cutoff backtests
    never inherit materialized manual overrides.
    """
    if not has_table(conn, "discovery_motifs"):
        return {"papers_scanned": 0, "motif_postings": 0}

    use_v2 = has_table(conn, "paper_analyses")
    has_auto_sidecar = has_table(conn, "paper_analysis_auto_values")
    conn.execute("DELETE FROM discovery_motifs")

    if use_v2:
        if has_auto_sidecar:
            sql = """
                WITH canonical_pa AS (
                    SELECT pa.paper_id, pa.profile_id,
                           CASE WHEN pa.source_layer = 'manual_override' AND av.paper_id IS NOT NULL
                                THEN COALESCE(av.validation_tier, 0)
                                ELSE COALESCE(pa.validation_tier, 0)
                           END AS auto_validation_tier,
                           ROW_NUMBER() OVER (
                               PARTITION BY pa.paper_id
                               ORDER BY CASE WHEN pa.source_layer = 'auto' THEN 0 ELSE 1 END ASC,
                                        pa.analyzed_at DESC,
                                        pa.profile_id ASC
                           ) AS rn
                    FROM paper_analyses pa
                    LEFT JOIN paper_analysis_auto_values av
                      ON av.paper_id = pa.paper_id AND av.profile_id = pa.profile_id
                )
                SELECT p.paper_id, p.title, p.abstract, p.year,
                       COALESCE(cpa.profile_id, 'interdisciplinary_science') AS profile_id,
                       COALESCE(cpa.auto_validation_tier, 0) AS validation_tier
                FROM papers p
                LEFT JOIN canonical_pa cpa ON p.paper_id = cpa.paper_id AND cpa.rn = 1
                ORDER BY p.paper_id ASC
            """
        else:
            sql = """
                WITH canonical_pa AS (
                    SELECT pa.paper_id, pa.profile_id,
                           COALESCE(pa.validation_tier, 0) AS auto_validation_tier,
                           ROW_NUMBER() OVER (
                               PARTITION BY pa.paper_id
                               ORDER BY CASE WHEN pa.source_layer = 'auto' THEN 0 ELSE 1 END ASC,
                                        pa.analyzed_at DESC,
                                        pa.profile_id ASC
                           ) AS rn
                    FROM paper_analyses pa
                )
                SELECT p.paper_id, p.title, p.abstract, p.year,
                       COALESCE(cpa.profile_id, 'interdisciplinary_science') AS profile_id,
                       COALESCE(cpa.auto_validation_tier, 0) AS validation_tier
                FROM papers p
                LEFT JOIN canonical_pa cpa ON p.paper_id = cpa.paper_id AND cpa.rn = 1
                ORDER BY p.paper_id ASC
            """
    else:
        sql = """
            SELECT p.paper_id, p.title, p.abstract, p.year,
                   COALESCE(NULLIF(p.domain_tag, ''), 'interdisciplinary_science') AS profile_id,
                   0 AS validation_tier
            FROM papers p
            ORDER BY p.paper_id ASC
        """

    cur = conn.execute(sql)
    papers_scanned = 0
    postings_written = 0
    buf: list[tuple[Any, ...]] = []

    while True:
        chunk = cur.fetchmany(batch_size)
        if not chunk:
            break
        for r in chunk:
            papers_scanned += 1
            fp = extract_structural_motifs(r["title"] or "", r["abstract"] or "", collect_evidence=False)
            for mk, w in fp.weights.items():
                strength_int = max(1, min(255, int(round(w * 255))))
                buf.append((
                    r["paper_id"],
                    mk,
                    strength_int,
                    fp.role_masks.get(mk, 0),
                    r["profile_id"] or "interdisciplinary_science",
                    r["year"],
                    int(r["validation_tier"] or 0),
                ))
        if len(buf) >= 5000:
            conn.executemany(
                "INSERT OR REPLACE INTO discovery_motifs (paper_id, motif_key, strength, role_mask, profile_id, year, validation_tier) VALUES (?,?,?,?,?,?,?)",
                buf,
            )
            postings_written += len(buf)
            buf.clear()

    if buf:
        conn.executemany(
            "INSERT OR REPLACE INTO discovery_motifs (paper_id, motif_key, strength, role_mask, profile_id, year, validation_tier) VALUES (?,?,?,?,?,?,?)",
            buf,
        )
        postings_written += len(buf)
        buf.clear()

    return {"papers_scanned": papers_scanned, "motif_postings": postings_written}


# ---------------------------------------------------------------------------
# L4 Transfer Feasibility & Assumption-Conflict Guardrails
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TransferGuardrail:
    rule_id: str
    severity: str  # "high" | "medium"
    source_re: re.Pattern[str]
    source_aligned_re: re.Pattern[str]
    target_re: re.Pattern[str]
    precaution_profiles: tuple[str, ...]
    source_assumption_en: str
    source_assumption_zh: str
    target_constraint_en: str
    target_constraint_zh: str
    adaptation_en: str
    adaptation_zh: str
    validation_en: str
    validation_zh: str


SAFETY_CRITICAL_PROFILES = ("safety_evacuation", "biomedicine_clinical")

TRANSFER_GUARDRAILS: tuple[TransferGuardrail, ...] = (
    TransferGuardrail(
        rule_id="F01",
        severity="high",
        source_re=re.compile(
            r"\b(?:preempt(?:ive|ion|ed|ing)?|interrupt(?:ible|ion)|drop(?:ping)?\s+packets?|discard(?:ing)?\s+jobs?|abort(?:ing)?\s+tasks?)\b"
            r"|(?:允许抢占|可抢占|抢占式调度|可中断任务|允许中断|可丢弃任务)",
            re.I,
        ),
        source_aligned_re=re.compile(
            r"\b(?:non[- ]?preempt(?:ive|ion)|non[- ]?interruptible|uninterruptible|"
            r"(?:no|without|forbids?|prohibits?|disallows?|prevents?|bans?)\s+(?:task\s+|job\s+)?(?:preemption|interruption)|"
            r"(?:preemption|interruption)\s+(?:is\s+)?(?:prohibited|forbidden|disallowed|not\s+permitted|not\s+allowed)|"
            r"cannot\s+be\s+(?:preempted|interrupted))\b"
            r"|(?:不可抢占|非抢占|禁止抢占|严禁抢占|不允许抢占|不得抢占|不可中断|不得中断|禁止中断|不允许中断)",
            re.I,
        ),
        target_re=re.compile(
            r"\b(?:non[- ]?preemptive|life[- ]?safety|critical\s+patient|icu|ventilator|evacuat\w*|clinical|surgical)\b"
            r"|(?:危重|生命安全|疏散|不可中断|不可抢占)",
            re.I,
        ),
        precaution_profiles=SAFETY_CRITICAL_PROFILES,
        source_assumption_en="Task preemption, interruption, or dropping is permitted",
        source_assumption_zh="源方法假设任务可被抢占、中断或丢弃",
        target_constraint_en="Ongoing life-safety / clinical tasks are non-interruptible",
        target_constraint_zh="目标场景中生命安全/危重转运任务不可随意中断",
        adaptation_en="Enforce strict non-preemptive task locks and safe handover checkpoints.",
        adaptation_zh="必须加入不可抢占任务锁与安全交接检查点约束。",
        validation_en="Verify zero mid-transfer aborts across 100% of simulated disruption scenarios.",
        validation_zh="在全部仿真扰动情景中验证中途被迫中断率为 0。",
    ),
    TransferGuardrail(
        rule_id="F02",
        severity="high",
        source_re=re.compile(
            r"\b(?:unlimited\s+(?:buffers?|capacity|waiting)|infinite\s+(?:queues?|buffers?|capacity)|unbounded\s+(?:wait|queues?|buffers?|capacity))\b"
            r"|(?:无限缓冲|无限容量|无限等待|无界队列)",
            re.I,
        ),
        source_aligned_re=re.compile(
            r"\b(?:finite\s+(?:buffers?|capacit(?:y|ies)|queues?|waiting|storage)|bounded\s+(?:buffers?|queues?|capacity)|"
            r"limited\s+(?:buffers?|capacity|beds|space)|blocking\s+(?:flow\s*shop|queues?|constraints?)|capacity\s+constraints?)\b"
            r"|(?:有限缓冲|有限容量|容量上限|有界队列|阻塞约束|接收能力有限)",
            re.I,
        ),
        target_re=re.compile(
            r"\b(?:finite\s+capacity|limited\s+(?:beds|space|equipment|staff)|receiving\s+capacity|evacuat\w*|congestion)\b"
            r"|(?:有限容量|接收能力有限|设备有限|拥堵)",
            re.I,
        ),
        precaution_profiles=("safety_evacuation", "biomedicine_clinical", "engineering_energy_robotics"),
        source_assumption_en="Unlimited waiting room or infinite downstream buffer",
        source_assumption_zh="源方法隐含无限缓冲或可无限等待假设",
        target_constraint_en="Physical receiving capacity and holding space are strictly bounded",
        target_constraint_zh="物理接收容量与暂存空间存在严格硬上限",
        adaptation_en="Add explicit finite buffer/blocking equations and overflow rerouting protocols.",
        adaptation_zh="显式引入有限缓冲/阻塞方程与满员溢出改道机制。",
        validation_en="Stress-test at 120%–150% surge load to measure queue overflow and blocking duration.",
        validation_zh="在 120%–150% 峰值负荷下压测排队溢出率与阻塞持续时间。",
    ),
    TransferGuardrail(
        rule_id="F03",
        severity="high",
        source_re=re.compile(
            r"\b(?:expected\s+(?:cost|delay|makespan)|average\s+(?:waiting|completion)\s+time|mean\s+(?:throughput|latency|reward)|mean[- ]only\s+objective)\b"
            r"|(?:仅优化期望|只考虑平均等待|仅优化均值|均值目标)",
            re.I,
        ),
        source_aligned_re=re.compile(
            r"\b(?:cvar|conditional\s+value[- ]at[- ]risk|tail[- ]?risk|worst[- ]case\s+(?:delay|risk|loss|optimization|bound)|"
            r"quantile\s+(?:constraint|bound|regression)|95th\s+percentile|99th\s+percentile|distributionally\s+robust|minimax)\b"
            r"|(?:尾部风险|条件风险价值|高分位数|最坏情况|极端风险|分布鲁棒)",
            re.I,
        ),
        target_re=re.compile(
            r"\b(?:extreme|disaster|worst[- ]case|tail\s+risk|cvar|critical\s+patient|mortality|fatality|evacuat\w*)\b"
            r"|(?:极端灾害|尾部风险|危重|生命安全|最坏情况)",
            re.I,
        ),
        precaution_profiles=SAFETY_CRITICAL_PROFILES,
        source_assumption_en="Optimizes mean/expected efficiency only",
        source_assumption_zh="源方法仅优化均值/期望效率",
        target_constraint_en="Catastrophic tail delays carry disproportionate safety risk",
        target_constraint_zh="极端长尾延误会带来灾难性安全后果",
        adaptation_en="Augment mean objectives with 95th/99th-percentile delay or CVaR tail-risk bounds.",
        adaptation_zh="将均值目标扩展为均值 + 95%/99% 分位数或 CVaR 尾部风险硬约束。",
        validation_en="Report mean, P95, P99, and CVaR-95 across heavy-tailed stress distributions.",
        validation_zh="在厚尾扰动分布下同时报告均值、P95、P99 与 CVaR-95。",
    ),
    TransferGuardrail(
        rule_id="F04",
        severity="medium",
        source_re=re.compile(
            r"\b(?:total\s+throughput|aggregate\s+(?:efficiency|utility|profit)|makespan[- ]only|\bmakespan\b|system[- ]wide\s+average)\b"
            r"|(?:仅追求总效率|总量最大化|仅优化总完工时间)",
            re.I,
        ),
        source_aligned_re=re.compile(
            r"\b(?:fairness\s+(?:constraints?|index|objective|metric|guarantee)|jain'?s?\s+fairness|group\s+fairness|fair\s+division|max[- ]min\s+fair(?:ness)?|proportional\s+fairness|"
            r"envy[- ]free|starvation[- ]free|priority\s+aging|aging\s+schedul\w*|waiting[- ]time\s+(?:caps?|bounds?)|equity\s+(?:constraint|objective|metric)|gini\s+(?:index|coefficient))\b"
            r"|(?:公平约束|公平性约束|公平性指标|防饥饿|优先级老化|等待时间上限|兼顾公平|最大最小公平)",
            re.I,
        ),
        target_re=re.compile(
            r"\b(?:fairness|equity|vulnerable|triage|disparity|prioritarian|ethics|justice)\b"
            r"|(?:公平|弱势|伦理|分级|优先)",
            re.I,
        ),
        precaution_profiles=("safety_evacuation", "biomedicine_clinical", "law_public_policy", "philosophy_ethics"),
        source_assumption_en="Aggregate throughput maximization can starve low-priority subgroups",
        source_assumption_zh="源方法追求总量最大化，可能导致弱势/低优先级子群饥饿",
        target_constraint_en="Subgroup fairness and maximum wait-time bounds are required",
        target_constraint_zh="目标领域要求兼顾子群公平性与最大等待时间上限",
        adaptation_en="Incorporate priority-aging weights, max-min fairness, or explicit subgroup delay caps.",
        adaptation_zh="引入优先级老化权重、最大最小公平约束或子群最大等待上限。",
        validation_en="Audit subgroup Gini/max-min delay gap alongside overall completion time.",
        validation_zh="在评估总效率的同时审计各子群等待差异与最大等待上限。",
    ),
    TransferGuardrail(
        rule_id="F05",
        severity="medium",
        source_re=re.compile(
            r"\b(?:perfect\s+information|full(?:y)?\s+observ(?:able|ed)|deterministic\s+(?:state|travel|service)|known\s+(?:in\s+advance|a\s+priori))\b"
            r"|(?:完全信息|完全可观测|状态完全已知|确定性状态)",
            re.I,
        ),
        source_aligned_re=re.compile(
            r"\b(?:imperfect\s+information|incomplete\s+information|partial(?:ly)?\s+observ(?:able|ed|ability)|\bpomdp\b|"
            r"noisy\s+observations?|uncertain\s+state|non[- ]?deterministic|stochastic\s+(?:state|travel|service))\b"
            r"|(?:部分可观测|不完全信息|观测噪声|状态不确定|信息滞后)",
            re.I,
        ),
        target_re=re.compile(
            r"\b(?:uncertain|stochastic|noisy|partial(?:ly)?\s+observ\w*|emergency|disaster|real[- ]time|sensor)\b"
            r"|(?:不确定|随机|实时|应急|信息延迟)",
            re.I,
        ),
        precaution_profiles=SAFETY_CRITICAL_PROFILES,
        source_assumption_en="Assumes fully observed, noise-free real-time state",
        source_assumption_zh="源方法假设全局状态完全可观测且无噪声",
        target_constraint_en="Field operations suffer reporting lag, missingness, and sensor/communication dropouts",
        target_constraint_zh="现实场景存在信息上报延迟、数据缺失与通信中断",
        adaptation_en="Add state-estimation buffering and test policy degradation under stale observations.",
        adaptation_zh="引入状态估计缓冲机制，并加入信息滞后/丢包下的稳健降级策略。",
        validation_en="Run observation-dropout & 1–5 min reporting-lag ablation tests.",
        validation_zh="开展观测丢失与 1–5 分钟上报延迟的消融稳健性测试。",
    ),
    TransferGuardrail(
        rule_id="F06",
        severity="medium",
        source_re=re.compile(
            r"\b(?:offline\s+(?:optimization|solver|planning)|hours?\s+of\s+computation|exact\s+branch[- ]and[- ]bound|np[- ]hard\s+exact)\b"
            r"|(?:离线精确求解|离线优化|高耗时计算)",
            re.I,
        ),
        source_aligned_re=re.compile(
            r"\b(?:online\s+(?:algorithm|heuristic|scheduling|dispatch|policy|optimization)|real[- ]time\s+(?:dispatch|scheduling|control|routing|policy)|"
            r"rolling[- ]horizon|receding[- ]horizon|sub[- ]second|millisecond|low[- ]latency)\b"
            r"|(?:在线启发式|在线算法|实时调度|实时决策|滚动时域|滚动优化)",
            re.I,
        ),
        target_re=re.compile(
            r"\b(?:real[- ]time|online\s+dispatch|emergency|dynamic\s+rerouting|evacuat\w*|urgent)\b"
            r"|(?:实时|应急|动态调度|疏散)",
            re.I,
        ),
        precaution_profiles=("safety_evacuation", "engineering_energy_robotics"),
        source_assumption_en="Offline exact solver with high computation latency",
        source_assumption_zh="源方法为高耗时离线精确求解器",
        target_constraint_en="Decisions must execute within strict real-time latency budgets",
        target_constraint_zh="目标任务要求秒级/分钟级实时决策响应",
        adaptation_en="Derive rolling-horizon heuristics, warm-start MIP, or fast surrogate approximations with fallback rules.",
        adaptation_zh="需改造为滚动时域启发式、热启动求解或代理加速策略，并配置兜底规则。",
        validation_en="Benchmark wall-clock solve latency under peak instance scale against operational deadlines.",
        validation_zh="在最大实例规模下实测端到端求解耗时是否满足现场时限。",
    ),
    TransferGuardrail(
        rule_id="F07",
        severity="medium",
        source_re=re.compile(
            r"\b(?:homogeneous\s+(?:servers?|machines?|resources?|agents?)|identical\s+(?:machines?|vehicles?)|interchangeable\s+workers?)\b"
            r"|(?:同质服务器|同质资源|完全可互换)",
            re.I,
        ),
        source_aligned_re=re.compile(
            r"\b(?:heterogeneous\s+(?:servers?|machines?|resources?|agents?|vehicles?|staff)|non[- ]?homogeneous|"
            r"skill[- ]based|skill\s+constraints?|eligibility\s+matrix|specialized\s+(?:servers?|machines?|resources?))\b"
            r"|(?:异质资源|异质设备|资质约束|资质匹配|能力差异|多技能)",
            re.I,
        ),
        target_re=re.compile(
            r"\b(?:specialized\s+(?:staff|equipment)|icu|ventilator|ambulance|skill|eligibility|heterogeneous)\b"
            r"|(?:专业人员|转运设备|危重|异质|资质)",
            re.I,
        ),
        precaution_profiles=SAFETY_CRITICAL_PROFILES,
        source_assumption_en="Assumes interchangeable / homogeneous servers or resources",
        source_assumption_zh="源方法假设资源或服务台完全同质可互换",
        target_constraint_en="Staff qualifications, life-support equipment, and vehicle eligibility are strictly constrained",
        target_constraint_zh="医护资质、生命支持设备与转运工具存在严格匹配门槛",
        adaptation_en="Introduce resource-task eligibility matrices and coupled multi-resource synchronization constraints.",
        adaptation_zh="加入资源-任务资质匹配矩阵与多资源同步约束。",
        validation_en="Audit 0 eligibility violations and test sensitivity to specialized-staff bottlenecks.",
        validation_zh="核验 0 资质错配，并测试稀缺专业人员/设备瓶颈下的敏感性。",
    ),
    TransferGuardrail(
        rule_id="F08",
        severity="medium",
        source_re=re.compile(
            r"\b(?:fully\s+compliant|perfectly\s+rational\s+agents?|rational\s+agents?|deterministic\s+execution|automated\s+machines?)\b"
            r"|(?:完全服从|完全理性|确定性执行)",
            re.I,
        ),
        source_aligned_re=re.compile(
            r"\b(?:bounded(?:ly)?\s+rational(?:ity)?|non[- ]?compliance|imperfect\s+compliance|partial\s+compliance|"
            r"behavioral\s+(?:variability|variance|compliance|heterogeneity)|prospect\s+theory)\b"
            r"|(?:有限理性|不完全依从|依从率|行为差异|行为波动)",
            re.I,
        ),
        target_re=re.compile(
            r"\b(?:human|patient|evacuee|staff|crowd|behavior|compliance|panic)\b"
            r"|(?:人群|患者|医护|行为|依从)",
            re.I,
        ),
        precaution_profiles=("safety_evacuation", "psychology_education", "biomedicine_clinical"),
        source_assumption_en="Assumes deterministic / fully compliant automated agents",
        source_assumption_zh="源方法假设执行主体完全理性且严格服从指令",
        target_constraint_en="Human operators and affected populations exhibit behavioral variance and bounded compliance",
        target_constraint_zh="人类执行者与受众存在行为波动、认知负荷与有限依从性",
        adaptation_en="Couple optimization rules with behavioral compliance distributions and simplified actionable commands.",
        adaptation_zh="将优化策略与人因依从分布耦合，并简化为现场可执行的清晰指令。",
        validation_en="Run sensitivity sweeps from 60% to 100% human compliance rates.",
        validation_zh="在 60%–100% 人工依从率区间内执行敏感性扫描。",
    ),
)

_UNICODE_HYPHEN_RE = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2212]")
_FALSE_NEGATOR_RE = re.compile(r"(?:\bnot\s+only\b|不仅|不但)\s*$", re.I)
_PRE_NEG_RE = re.compile(
    r"(?:\b(?:non[- ]?$|no|not|never|without|cannot|can't|must\s+not|does\s+not|do\s+not|did\s+not|"
    r"forbid(?:s|den|ding)?|prohibit(?:s|ed|ing)?|disallow(?:s|ed|ing)?|prevent(?:s|ed|ing)?|"
    r"exclude(?:s|d|ing)?|avoid(?:s|ed|ing)?|ignore(?:s|d|ing)?|ban(?:s|ned|ning)?|disable(?:s|d)?|"
    r"unlike|instead\s+of|rather\s+than|relax(?:es|ing)?\s+(?:the\s+)?|free\s+of|absent|lacks?)\b|"
    r"(?:不可|不能|禁止|严禁|不允许|不得|拒绝|非|无|无需|未采用|不采用|不假设|摒弃|摆脱|避免|忽略|区别于|不同于))",
    re.I,
)
_POST_NEG_RE = re.compile(
    r"^\s*(?:is|are|was|were|be|being)?\s*(?:strictly\s+)?(?:prohibited|forbidden|disallowed|not\s+permitted|not\s+allowed|excluded|impossible|avoided|banned)\b"
    r"|^\s*(?:被禁止|不允许|不可行|不得使用|不适用)",
    re.I,
)
_CLAUSE_BOUNDARY_RE = re.compile(r"[.;!?。；！？\n]")


def _norm_hyphens_preserve_len(text: str) -> str:
    return _UNICODE_HYPHEN_RE.sub("-", text or "")


def _is_negated_context(norm_text: str, start: int, end: int) -> bool:
    """Check clause-local left/right negation around `[start:end]`."""
    lo = max(0, start - 48)
    left = norm_text[lo:start]
    # Keep only text after last clause boundary
    parts = _CLAUSE_BOUNDARY_RE.split(left)
    left_clause = parts[-1]
    # Immediate hyphenated prefix like "non-preemptive" or "uninterruptible"
    if re.search(r"(?:^|[\s(/\[,;])(?:non|un)[- ]?$", left_clause, re.I):
        return True
    # Check left negation cue (excluding false negators like "not only" / "不仅")
    m_neg = None
    for cand in _PRE_NEG_RE.finditer(left_clause):
        m_neg = cand
    if m_neg is not None:
        between = left_clause[m_neg.end() :]
        if not _FALSE_NEGATOR_RE.search(left_clause[: m_neg.end()]) and len(between) <= 28:
            # Ensure contrast word like "but" didn't reset the polarity
            if not re.search(r"\b(?:but|however|whereas|while)\b|(?:但|但是|而|然而)", between, re.I):
                return True
    # Check post-match negation within same clause
    hi = min(len(norm_text), end + 36)
    right = _CLAUSE_BOUNDARY_RE.split(norm_text[end:hi])[0]
    if _POST_NEG_RE.search(right):
        return True
    return False


def _affirmed_matches(
    pattern: re.Pattern[str],
    norm_text: str,
    *,
    exclude_spans: list[tuple[int, int]] | None = None,
    treat_self_negated_as_affirmative: bool = False,
) -> list[re.Match[str]]:
    """Return all matches of `pattern` in `norm_text` that are not negated in their local clause."""
    out: list[re.Match[str]] = []
    for m in pattern.finditer(norm_text):
        if exclude_spans and any(a <= m.start() and m.end() <= b for a, b in exclude_spans):
            continue
        if not treat_self_negated_as_affirmative and _is_negated_context(norm_text, m.start(), m.end()):
            continue
        if treat_self_negated_as_affirmative:
            # For alignment phrases like "non-preemptive" or "fairness constraint", reject double-negation
            # such as "ignores fairness constraints" or "without CVaR"
            lo = max(0, m.start() - 32)
            left_clause = _CLAUSE_BOUNDARY_RE.split(norm_text[lo : m.start()])[-1]
            if re.search(
                r"(?:\b(?:without|ignores?|ignoring|lacks?|absent|no|not)\b|(?:忽略|不考虑|无|缺少))\s*(?:any\s+)?$",
                left_clause,
                re.I,
            ):
                continue
        out.append(m)
    return out


def assess_transfer_feasibility(
    *,
    source_text: str,
    target_text: str,
    source_profile: str,
    target_profile: str,
    shared_motifs: list[str],
    lang: str = "en",
    source_anchors: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Evaluate L4 transfer feasibility with polarity-aware assumption conflict guardrails."""
    is_zh = lang == "zh"
    norm_tgt = _norm_hyphens_preserve_len(target_text or "")

    # Evaluate per anchor when provided so one aligned anchor never hides another anchor's risky assumption
    anchor_units: list[tuple[str | None, str]] = (
        [(pid, _norm_hyphens_preserve_len(txt)) for pid, txt in source_anchors]
        if source_anchors
        else [(None, _norm_hyphens_preserve_len(source_text or ""))]
    )

    conflicts: list[dict[str, Any]] = []
    precautions: list[dict[str, Any]] = []
    verified_alignments: list[dict[str, Any]] = []
    adaptations: list[str] = []
    validations: list[str] = []

    for g in TRANSFER_GUARDRAILS:
        tgt_matches = _affirmed_matches(g.target_re, norm_tgt)
        tgt_m = tgt_matches[0] if tgt_matches else None
        profile_precaution = target_profile in g.precaution_profiles

        risk_hits: list[tuple[str | None, str, re.Match[str]]] = []
        aligned_hits: list[tuple[str | None, str, re.Match[str]]] = []

        for pid, norm_src in anchor_units:
            a_matches = _affirmed_matches(g.source_aligned_re, norm_src, treat_self_negated_as_affirmative=True)
            a_spans = [(m.start(), m.end()) for m in a_matches]
            r_matches = _affirmed_matches(g.source_re, norm_src, exclude_spans=a_spans)

            # For F03 (mean-only) and F04 (aggregate-only) and F06 (offline-only):
            # if the SAME anchor explicitly implements CVaR/fairness/online real-time dispatch,
            # mentioning "expected cost" or "makespan" or "offline baseline" does NOT make it mean/offline-only.
            if a_matches and g.rule_id in ("F03", "F04", "F06"):
                r_matches = []

            if a_matches:
                aligned_hits.append((pid, norm_src, a_matches[0]))
            if r_matches:
                risk_hits.append((pid, norm_src, r_matches[0]))

        if aligned_hits and not risk_hits:
            a_pid, a_txt, a_m = aligned_hits[0]
            verified_alignments.append({
                "rule_id": g.rule_id,
                "source_paper_id": a_pid,
                "source_evidence": _snippet_around(a_txt, a_m.start(), a_m.end(), 55),
                "target_constraint": g.target_constraint_zh if is_zh else g.target_constraint_en,
            })
            continue

        if risk_hits and aligned_hits:
            # Mixed across anchors (or explicit mixed wording inside an anchor): flag for manual review without auto-HIGH
            r_pid, r_txt, r_m = risk_hits[0]
            conflicts.append({
                "rule_id": g.rule_id,
                "severity": "medium",
                "basis": "mixed_source_evidence",
                "source_paper_id": r_pid,
                "source_assumption": g.source_assumption_zh if is_zh else g.source_assumption_en,
                "source_evidence": _snippet_around(r_txt, r_m.start(), r_m.end(), 55),
                "target_constraint": g.target_constraint_zh if is_zh else g.target_constraint_en,
                "target_evidence": _snippet_around(norm_tgt, tgt_m.start(), tgt_m.end(), 55) if tgt_m else None,
                "required_adaptation": g.adaptation_zh if is_zh else g.adaptation_en,
            })
            adp = g.adaptation_zh if is_zh else g.adaptation_en
            val = g.validation_zh if is_zh else g.validation_en
            if adp not in adaptations:
                adaptations.append(adp)
            if val not in validations:
                validations.append(val)
            continue

        if risk_hits and (tgt_m or profile_precaution):
            r_pid, r_txt, r_m = risk_hits[0]
            basis = "explicit_both" if tgt_m else "explicit_source_profile_precaution"
            conflicts.append({
                "rule_id": g.rule_id,
                "severity": g.severity,
                "basis": basis,
                "source_paper_id": r_pid,
                "source_assumption": g.source_assumption_zh if is_zh else g.source_assumption_en,
                "source_evidence": _snippet_around(r_txt, r_m.start(), r_m.end(), 55),
                "target_constraint": g.target_constraint_zh if is_zh else g.target_constraint_en,
                "target_evidence": _snippet_around(norm_tgt, tgt_m.start(), tgt_m.end(), 55) if tgt_m else None,
                "required_adaptation": g.adaptation_zh if is_zh else g.adaptation_en,
            })
            adp = g.adaptation_zh if is_zh else g.adaptation_en
            val = g.validation_zh if is_zh else g.validation_en
            if adp not in adaptations:
                adaptations.append(adp)
            if val not in validations:
                validations.append(val)
        elif (
            not risk_hits
            and not aligned_hits
            and tgt_m
            and profile_precaution
            and g.rule_id in ("F01", "F03", "F04")
            and source_profile != target_profile
        ):
            # Source assumption is not stated in abstract/title: keep as a non-assertive precaution (not an explicit conflict)
            precautions.append({
                "rule_id": g.rule_id,
                "severity": "low",
                "basis": "explicit_target_assumption_unknown",
                "check_prompt": (
                    f"核查源论文是否隐含假设「{g.source_assumption_zh}」（摘要未明确说明）"
                    if is_zh
                    else f"Verify whether source paper assumes: {g.source_assumption_en} (not stated in abstract)"
                ),
                "target_constraint": g.target_constraint_zh if is_zh else g.target_constraint_en,
                "target_evidence": _snippet_around(norm_tgt, tgt_m.start(), tgt_m.end(), 55),
                "required_adaptation": g.adaptation_zh if is_zh else g.adaptation_en,
            })

    # Always append motif-specific adaptations so every card has concrete engineering steps
    for mk in shared_motifs[:3]:
        m = MOTIF_BY_KEY.get(mk)
        if m:
            adp = m.adaptation_zh if is_zh else m.adaptation_en
            if adp not in adaptations:
                adaptations.append(adp)

    # Build a crisp 4-step testable validation blueprint
    if is_zh:
        base_steps = [
            "1. 独立文献核查：在目标学科权威库中复核该迁移路径是否已有相邻变体，避免重复造轮子。",
            "2. 对照基线构建：建立目标领域常规基线策略，并与改造后的跨学科方法在同口径影子仿真/历史数据上对比。",
            "3. 极端与边界压力测试：同时报告平均指标、95%/99% 尾部指标与关键约束违约率。",
            "4. 敏感性与失败边界披露：公开参数标定来源、消融实验结果及该迁移方法失效的边界条件。",
        ]
    else:
        base_steps = [
            "1. Independent literature check: verify across bibliographic databases whether adjacent target-domain variants already exist.",
            "2. Matched baseline comparison: benchmark the adapted method against conventional target-domain baselines on identical shadow simulation or historical datasets.",
            "3. Tail-risk & constraint stress-testing: report mean performance alongside 95th/99th-percentile tail metrics and hard-constraint violation rates.",
            "4. Sensitivity & failure-mode documentation: run parameter/ablation sweeps and explicitly document failure conditions before operational claims.",
        ]
    for extra_v in validations[:2]:
        base_steps.append(f"+ {extra_v}")

    # Only block when a single anchor (or undivided text) triggers >= 2 distinct HIGH explicit conflicts
    high_by_anchor: dict[str | None, set[str]] = {}
    for c in conflicts:
        if c["severity"] == "high" and c["basis"] == "explicit_both":
            high_by_anchor.setdefault(c.get("source_paper_id"), set()).add(c["rule_id"])
    max_anchor_high = max((len(v) for v in high_by_anchor.values()), default=0)

    any_explicit = [c for c in conflicts if c["basis"] in ("explicit_both", "explicit_source_profile_precaution", "mixed_source_evidence")]

    if max_anchor_high >= 2:
        status = "blocked_as_stated"
    elif any_explicit or precautions:
        status = "conditional"
    elif not shared_motifs:
        status = "needs_domain_review"
    else:
        status = "plausible"

    note = (
        "可证伪迁移假设：该推荐基于跨学科数学/机制结构相似性与当前语料覆盖，需经独立文献检索、目标领域约束改造与实证验证后方可确立创新性。"
        if is_zh
        else "Testable transfer hypothesis grounded in cross-disciplinary structural similarity and indexed corpus coverage; requires independent literature verification, constraint adaptation, and empirical validation."
    )

    return {
        "status": status,
        "assumption_conflicts": conflicts[:5],
        "precautions": precautions[:5],
        "verified_alignments": verified_alignments[:5],
        "required_adaptations": adaptations[:5],
        "validation_blueprint": base_steps,
        "feasibility_note": note,
    }
