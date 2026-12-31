from sqlalchemy.orm import Session
from models import Teacher, Question, Blueprint, GeneratedPaper
from auth import hash_password
from paper_generator import generate_balanced_paper

SUBJECT_NAME = "Artificial Intelligence & Machine Learning"
SUBJECT_CODE = "AIML301"

# 60 realistic, syllabus-aligned AIML questions across 5 Units (12 per unit = 60 questions)
# Per unit: 4x2M (2 Easy, 2 Medium) + 5x5M (2 Easy, 2 Medium, 1 Hard) + 3x10M (1 Medium, 2 Hard) = 63M/unit -> 315M total
# Note: AIML-U1-002 and AIML-U1-004 are intentionally near-duplicates so the Duplicate Detection module
# visibly flags a real pair while keeping 59 completely unique questions for paper generation.
SAMPLE_QUESTIONS = [
    # ======================== UNIT 1: Foundations of AI & Intelligent Agents (CO1) ========================
    ("AIML-U1-001", "Define an intelligent agent and distinguish between its sensors and actuators with an example.", 1, "Intelligent Agents", 2, "Easy", "Short Answer", "CO1", ["agents", "sensors", "basics"]),
    ("AIML-U1-002", "Explain the PEAS framework used to specify the task environment of an intelligent agent.", 1, "Task Environments", 2, "Easy", "Short Answer", "CO1", ["PEAS", "environment", "agents"]),
    ("AIML-U1-003", "Differentiate between a fully observable and a partially observable environment.", 1, "Task Environments", 2, "Medium", "Short Answer", "CO1", ["observability", "environment"]),
    ("AIML-U1-004", "Explain the PEAS framework to describe the task environment of an intelligent agent.", 1, "Task Environments", 2, "Medium", "Short Answer", "CO1", ["PEAS", "environment", "review"]),
    ("AIML-U1-005", "Describe the four fundamental views of Artificial Intelligence proposed by Russell and Norvig.", 1, "Foundations of AI", 5, "Easy", "Descriptive", "CO1", ["history", "rationality", "AI views"]),
    ("AIML-U1-006", "Compare simple reflex agents, model-based reflex agents, and goal-based agents with neat block diagrams.", 1, "Agent Architectures", 5, "Easy", "Descriptive", "CO1", ["reflex", "goal-based", "architecture"]),
    ("AIML-U1-007", "Formulate the Vacuum Cleaner World and 8-Puzzle as state-space search problems specifying initial state, actions, transition model, and goal test.", 1, "Problem Formulation", 5, "Medium", "Problem Solving", "CO1", ["state-space", "8-puzzle", "formulation"]),
    ("AIML-U1-008", "Analyze why Turing Test alone may not be sufficient to evaluate modern machine rationality.", 1, "Foundations of AI", 5, "Medium", "Analytical", "CO1", ["turing test", "rationality", "ethics"]),
    ("AIML-U1-009", "Evaluate the properties of task environments for an autonomous delivery drone versus a chess-playing program across all seven dimensions.", 1, "Task Environments", 5, "Hard", "Analytical", "CO1", ["autonomous", "chess", "environments"]),
    ("AIML-U1-010", "Design a complete utility-based agent architecture for an automated hospital triage system, including PEAS specification and conflict resolution rules.", 1, "Agent Architectures", 10, "Medium", "Descriptive", "CO1", ["utility-agent", "healthcare", "design"]),
    ("AIML-U1-011", "Analyze Breadth-First Search, Depth-First Search, and Iterative Deepening Search with respect to completeness, optimality, time, and space complexity using a concrete branching factor example.", 1, "Uninformed Search", 10, "Hard", "Analytical", "CO1", ["BFS", "DFS", "IDS", "complexity"]),
    ("AIML-U1-012", "Trace the complete execution of A* search on a weighted 7-node city navigation graph with given heuristic values, verify admissibility and consistency, and derive the optimal path cost.", 1, "Informed Search", 10, "Hard", "Numerical", "CO1", ["A-star", "heuristic", "admissibility"]),

    # ======================== UNIT 2: Knowledge Representation, Logic & Reasoning (CO2) ========================
    ("AIML-U2-001", "Define Horn clause in propositional logic and state why it is useful for forward chaining.", 2, "Propositional Logic", 2, "Easy", "Short Answer", "CO2", ["logic", "horn clause", "inference"]),
    ("AIML-U2-002", "Write the syntax difference between universal and existential quantifiers in First-Order Logic.", 2, "First-Order Logic", 2, "Easy", "Short Answer", "CO2", ["FOL", "quantifiers"]),
    ("AIML-U2-003", "State Bayes' Theorem and explain the meaning of prior, likelihood, and posterior probabilities.", 2, "Probabilistic Reasoning", 2, "Medium", "Short Answer", "CO2", ["bayes", "probability"]),
    ("AIML-U2-004", "What is a heuristic function and why is monotonicity (consistency) stronger than admissibility?", 2, "Informed Search", 2, "Medium", "Short Answer", "CO2", ["heuristic", "consistency"]),
    ("AIML-U2-005", "Explain semantic networks and frames as knowledge representation schemes with suitable examples.", 2, "Knowledge Representation", 5, "Easy", "Descriptive", "CO2", ["semantic networks", "frames", "KR"]),
    ("AIML-U2-006", "Translate five given English statements about university course prerequisites into well-formed First-Order Logic sentences.", 2, "First-Order Logic", 5, "Easy", "Problem Solving", "CO2", ["FOL", "translation"]),
    ("AIML-U2-007", "Apply the unification algorithm step by step to determine the Most General Unifier (MGU) for a pair of complex predicate literals.", 2, "Inference in FOL", 5, "Medium", "Numerical", "CO2", ["unification", "MGU", "FOL"]),
    ("AIML-U2-008", "Compare forward chaining and backward chaining inference strategies in rule-based expert systems.", 2, "Rule-Based Systems", 5, "Medium", "Analytical", "CO2", ["forward chaining", "backward chaining"]),
    ("AIML-U2-009", "Prove a given theorem in propositional logic by converting axioms into Conjunctive Normal Form (CNF) and applying resolution refutation.", 2, "Resolution", 5, "Hard", "Problem Solving", "CO2", ["CNF", "resolution", "proof"]),
    ("AIML-U2-010", "Construct a Bayesian Belief Network for a smart-home burglary alarm scenario and explain how conditional independence reduces the number of probability parameters.", 2, "Bayesian Networks", 10, "Medium", "Descriptive", "CO2", ["bayesian network", "independence", "uncertainty"]),
    ("AIML-U2-011", "Calculate exact posterior probabilities using variable elimination on a 4-node Bayesian Network and evaluate how evidence propagation alters prior beliefs.", 2, "Bayesian Networks", 10, "Hard", "Numerical", "CO2", ["variable elimination", "inference", "probability"]),
    ("AIML-U2-012", "Solve a constraint satisfaction problem (Map Coloring with 6 regions and 3 colors) using backtracking, Minimum Remaining Values (MRV), degree heuristic, and forward checking.", 2, "Constraint Satisfaction", 10, "Hard", "Problem Solving", "CO2", ["CSP", "MRV", "forward checking"]),

    # ======================== UNIT 3: Supervised Learning & Regression/Classification (CO3) ========================
    ("AIML-U3-001", "Distinguish between supervised learning, unsupervised learning, and reinforcement learning.", 3, "ML Paradigms", 2, "Easy", "Short Answer", "CO3", ["paradigms", "supervised", "unsupervised"]),
    ("AIML-U3-002", "Define overfitting and underfitting in the context of model generalization.", 3, "Bias-Variance", 2, "Easy", "Short Answer", "CO3", ["overfitting", "underfitting"]),
    ("AIML-U3-003", "Why is feature scaling (normalization or standardization) critical for k-Nearest Neighbors?", 3, "Feature Engineering", 2, "Medium", "Short Answer", "CO3", ["scaling", "kNN", "preprocessing"]),
    ("AIML-U3-004", "Write the mathematical formulation of the sigmoid activation function and its derivative.", 3, "Logistic Regression", 2, "Medium", "Short Answer", "CO3", ["sigmoid", "logistic regression"]),
    ("AIML-U3-005", "Explain the complete end-to-end machine learning workflow from raw data collection to deployment monitoring.", 3, "ML Pipeline", 5, "Easy", "Descriptive", "CO3", ["pipeline", "workflow", "deployment"]),
    ("AIML-U3-006", "Describe L1 (Lasso) and L2 (Ridge) regularization techniques and explain how they control model complexity.", 3, "Regularization", 5, "Easy", "Descriptive", "CO3", ["lasso", "ridge", "regularization"]),
    ("AIML-U3-007", "Compute Ordinary Least Squares (OLS) regression coefficients and R-squared score for a given 5-point housing price dataset.", 3, "Linear Regression", 5, "Medium", "Numerical", "CO3", ["OLS", "linear regression", "R2"]),
    ("AIML-U3-008", "Given a binary confusion matrix (TP=45, FP=5, FN=10, TN=40), compute accuracy, precision, recall, F1-score, and discuss metric trade-offs for medical diagnosis.", 3, "Model Evaluation", 5, "Medium", "Numerical", "CO3", ["confusion matrix", "precision", "recall", "F1"]),
    ("AIML-U3-009", "Critically evaluate the bias-variance decomposition of expected prediction error and derive how ensemble bagging lowers variance.", 3, "Bias-Variance", 5, "Hard", "Analytical", "CO3", ["bias-variance", "bagging", "derivation"]),
    ("AIML-U3-010", "Build a Decision Tree from scratch using the ID3 algorithm by calculating Shannon entropy and information gain for a provided customer-churn table.", 3, "Decision Trees", 10, "Medium", "Numerical", "CO3", ["ID3", "entropy", "information gain"]),
    ("AIML-U3-011", "Derive the Support Vector Machine (SVM) primal and dual optimization formulations for linearly separable data and explain the kernel trick for nonlinear boundaries.", 3, "Support Vector Machines", 10, "Hard", "Analytical", "CO3", ["SVM", "margin", "kernel trick"]),
    ("AIML-U3-012", "Compare Naive Bayes, Logistic Regression, Random Forest, and Gradient Boosting across interpretability, scalability, missing-data handling, and class imbalance in a real-world fraud detection pipeline.", 3, "Ensemble & Classification", 10, "Hard", "Problem Solving", "CO3", ["random forest", "boosting", "fraud detection"]),

    # ======================== UNIT 4: Unsupervised Learning & Dimensionality Reduction (CO4) ========================
    ("AIML-U4-001", "State two key limitations of the standard K-Means clustering algorithm.", 4, "Clustering", 2, "Easy", "Short Answer", "CO4", ["kmeans", "clustering", "limitations"]),
    ("AIML-U4-002", "Define dendrogram in the context of hierarchical agglomerative clustering.", 4, "Hierarchical Clustering", 2, "Easy", "Short Answer", "CO4", ["dendrogram", "hierarchical"]),
    ("AIML-U4-003", "What is the purpose of the Silhouette score in evaluating unlabeled clusters?", 4, "Cluster Evaluation", 2, "Medium", "Short Answer", "CO4", ["silhouette", "evaluation"]),
    ("AIML-U4-004", "Explain the curse of dimensionality and its impact on Euclidean distance metrics.", 4, "Dimensionality Reduction", 2, "Medium", "Short Answer", "CO4", ["curse", "distance", "PCA"]),
    ("AIML-U4-005", "Explain the Elbow method and Gap statistic for choosing the optimal number of clusters K.", 4, "Cluster Evaluation", 5, "Easy", "Descriptive", "CO4", ["elbow", "K selection", "WCSS"]),
    ("AIML-U4-006", "Compare single-linkage, complete-linkage, and Ward's linkage criteria in agglomerative clustering.", 4, "Hierarchical Clustering", 5, "Easy", "Descriptive", "CO4", ["linkage", "agglomerative"]),
    ("AIML-U4-007", "Execute two iterations of K-Means clustering (K=2) manually on six 2D data points and report updated centroids and sum of squared errors.", 4, "Clustering", 5, "Medium", "Numerical", "CO4", ["kmeans", "iterations", "SSE"]),
    ("AIML-U4-008", "Describe the DBSCAN algorithm defining core, border, and noise points and illustrate how it handles non-convex clusters.", 4, "Density Clustering", 5, "Medium", "Analytical", "CO4", ["DBSCAN", "density", "outliers"]),
    ("AIML-U4-009", "Apply the Apriori algorithm on a 5-transaction retail dataset with minimum support=40% and confidence=60% to extract strong association rules.", 4, "Association Rules", 5, "Hard", "Numerical", "CO4", ["apriori", "support", "confidence"]),
    ("AIML-U4-010", "Explain the mathematical intuition behind Principal Component Analysis (PCA) including covariance matrix computation, eigenvalues, explained variance ratio, and scree plots.", 4, "PCA", 10, "Medium", "Descriptive", "CO4", ["PCA", "eigenvalues", "variance"]),
    ("AIML-U4-011", "Given a 2D covariance matrix, compute eigenvalues, eigenvectors, principal components, and project four normalized observations onto the first principal axis, verifying reconstruction error.", 4, "PCA", 10, "Hard", "Numerical", "CO4", ["PCA", "projection", "reconstruction"]),
    ("AIML-U4-012", "Contrast Gaussian Mixture Models (GMM) fitted via Expectation-Maximization (EM) against K-Means and t-SNE for visualizing and segmenting high-dimensional biomedical gene-expression profiles.", 4, "GMM & Manifold Learning", 10, "Hard", "Analytical", "CO4", ["GMM", "EM", "t-SNE", "bioinformatics"]),

    # ======================== UNIT 5: Neural Networks, Deep Learning & Responsible AI (CO5) ========================
    ("AIML-U5-001", "Why is a single-layer perceptron unable to solve the XOR classification problem?", 5, "Perceptrons", 2, "Easy", "Short Answer", "CO5", ["perceptron", "XOR", "linear"]),
    ("AIML-U5-002", "List two advantages of the ReLU activation function over the traditional tanh function.", 5, "Activation Functions", 2, "Easy", "Short Answer", "CO5", ["ReLU", "tanh", "gradients"]),
    ("AIML-U5-003", "Define dropout regularization and explain how it behaves differently during training and inference.", 5, "Deep Learning Regularization", 2, "Medium", "Short Answer", "CO5", ["dropout", "regularization"]),
    ("AIML-U5-004", "What is the role of the softmax layer in multi-class neural network classification?", 5, "Neural Architectures", 2, "Medium", "Short Answer", "CO5", ["softmax", "multiclass"]),
    ("AIML-U5-005", "Explain vanishing and exploding gradient problems in deep neural networks and summarize three mitigation techniques.", 5, "Optimization", 5, "Easy", "Descriptive", "CO5", ["gradients", "deep networks", "mitigation"]),
    ("AIML-U5-006", "Describe the roles of convolutional layers, pooling layers, stride, and padding in a Convolutional Neural Network (CNN).", 5, "CNNs", 5, "Easy", "Descriptive", "CO5", ["CNN", "pooling", "convolution"]),
    ("AIML-U5-007", "Calculate the output spatial dimension and total trainable parameter count for a 3-layer CNN given input size 64×64×3.", 5, "CNNs", 5, "Medium", "Numerical", "CO5", ["CNN", "parameters", "dimensions"]),
    ("AIML-U5-008", "Compare Batch Gradient Descent, Stochastic Gradient Descent (SGD), Momentum, and Adam optimizers in terms of convergence stability and memory cost.", 5, "Optimization", 5, "Medium", "Analytical", "CO5", ["SGD", "Adam", "momentum"]),
    ("AIML-U5-009", "Analyze the key ethical risks of deploying opaque AI models in credit scoring and propose concrete fairness metrics to audit bias.", 5, "Responsible AI", 5, "Hard", "Analytical", "CO5", ["fairness", "bias", "responsible AI"]),
    ("AIML-U5-010", "Explain the self-attention mechanism and multi-head attention architecture inside Transformers and discuss why they superseded RNNs for NLP.", 5, "Transformers", 10, "Medium", "Descriptive", "CO5", ["transformers", "attention", "NLP"]),
    ("AIML-U5-011", "Perform one complete forward pass and backpropagation weight update step on a 2-2-1 multi-layer perceptron using sigmoid activations, squared error loss, and learning rate 0.5.", 5, "Backpropagation", 10, "Hard", "Numerical", "CO5", ["backpropagation", "MLP", "chain rule"]),
    ("AIML-U5-012", "Architect a production-grade Retrieval-Augmented Generation (RAG) and Explainable AI monitoring system for clinical decision support, addressing hallucination mitigation, SHAP explainability, data drift, and privacy compliance.", 5, "Applied AI & XAI", 10, "Hard", "Problem Solving", "CO5", ["RAG", "XAI", "SHAP", "governance"]),
]


def seed_database(db: Session) -> None:
    """Idempotently seeds demo teacher, 60 AIML questions, 3 blueprints, and 1 sample validated paper."""
    # 1. Seed Demo Teacher
    demo_email = "teacher@smartbalancer.edu"
    teacher = db.query(Teacher).filter(Teacher.email == demo_email).first()
    if not teacher:
        teacher = Teacher(
            full_name="Dr. Ananya Rao",
            email=demo_email,
            department="Artificial Intelligence & Machine Learning",
            institution="National Institute of Engineering & Technology",
            password_hash=hash_password("Teacher@123"),
        )
        db.add(teacher)
        db.commit()
        db.refresh(teacher)

    # 2. Seed 60 Sample Questions if empty
    if db.query(Question).count() == 0:
        for code, text, unit, topic, marks, diff, qtype, co, tags in SAMPLE_QUESTIONS:
            db.add(
                Question(
                    question_code=code,
                    text=text,
                    subject=SUBJECT_NAME,
                    unit=unit,
                    topic=topic,
                    marks=marks,
                    difficulty=diff,
                    question_type=qtype,
                    learning_outcome=co,
                    tags=tags,
                )
            )
        db.commit()

    # 3. Seed Sample Blueprints if empty
    if db.query(Blueprint).count() == 0:
        bp_standard = Blueprint(
            name="Mid-Semester Balanced Exam (50 Marks)",
            college_name="National Institute of Engineering & Technology",
            department="Department of Artificial Intelligence & Machine Learning",
            subject=SUBJECT_NAME,
            subject_code=SUBJECT_CODE,
            exam_duration="2 Hours",
            total_marks=50,
            num_units=5,
            unit_marks={"1": 12, "2": 12, "3": 7, "4": 7, "5": 12},
            difficulty_distribution={"Easy": 14, "Medium": 21, "Hard": 15},
            marks_distribution={"2": 5, "5": 4, "10": 2},
            question_type_distribution={
                "Short Answer": 4,
                "Descriptive": 2,
                "Analytical": 1,
                "Numerical": 1,
                "Problem Solving": 1,
            },
            required_learning_outcomes=["CO1", "CO2", "CO3", "CO4", "CO5"],
            strict_difficulty=True,
            strict_question_types=False,
            allow_near_duplicates=False,
            similarity_threshold=0.78,
            description=(
                "Standard 50-mark balanced examination blueprint covering all 5 units "
                "and CO1–CO5 with Section A (5×2M), Section B (4×5M), and Section C (2×10M)."
            ),
            owner_id=teacher.id,
        )

        bp_equal = Blueprint(
            name="Equal Unit Weightage Exam (50 Marks)",
            college_name="National Institute of Engineering & Technology",
            department="Department of Artificial Intelligence & Machine Learning",
            subject=SUBJECT_NAME,
            subject_code=SUBJECT_CODE,
            exam_duration="2 Hours",
            total_marks=50,
            num_units=5,
            unit_marks={"1": 10, "2": 10, "3": 10, "4": 10, "5": 10},
            difficulty_distribution={"Easy": 10, "Medium": 20, "Hard": 20},
            marks_distribution={"2": 0, "5": 6, "10": 2},
            question_type_distribution={
                "Descriptive": 2,
                "Analytical": 2,
                "Numerical": 2,
            },
            required_learning_outcomes=["CO1", "CO2", "CO3", "CO4", "CO5"],
            strict_difficulty=True,
            strict_question_types=False,
            allow_near_duplicates=False,
            similarity_threshold=0.78,
            description=(
                "Equal 10-mark allocation per unit (Section B: 6×5M, Section C: 2×10M) "
                "ideal for comprehensive semester assessments."
            ),
            owner_id=teacher.id,
        )

        bp_conflict = Blueprint(
            name="Conflict Demo: Unit 3 Quota Overload (80 Marks)",
            college_name="National Institute of Engineering & Technology",
            department="Department of Artificial Intelligence & Machine Learning",
            subject=SUBJECT_NAME,
            subject_code=SUBJECT_CODE,
            exam_duration="3 Hours",
            total_marks=80,
            num_units=5,
            unit_marks={"1": 5, "2": 0, "3": 75, "4": 0, "5": 0},
            difficulty_distribution={"Easy": 10, "Medium": 30, "Hard": 40},
            marks_distribution={"2": 0, "5": 4, "10": 6},
            question_type_distribution={"Analytical": 3, "Numerical": 3},
            required_learning_outcomes=["CO1", "CO3"],
            strict_difficulty=True,
            strict_question_types=False,
            allow_near_duplicates=False,
            similarity_threshold=0.78,
            description=(
                "Intentionally over-constrained blueprint demonstrating how the Deterministic Quota "
                "Checker detects impossible Unit 3 requirements and suggests actionable fixes."
            ),
            owner_id=teacher.id,
        )

        db.add_all([bp_standard, bp_equal, bp_conflict])
        db.commit()
        db.refresh(bp_standard)

        # 4. Seed 1 valid pre-generated paper so Dashboard & Analytics look rich immediately
        bank_rows = db.query(Question).all()
        bank_dicts = [
            {
                "id": q.id,
                "question_code": q.question_code,
                "text": q.text,
                "subject": q.subject,
                "unit": q.unit,
                "topic": q.topic,
                "marks": q.marks,
                "difficulty": q.difficulty,
                "question_type": q.question_type,
                "learning_outcome": q.learning_outcome,
                "tags": q.tags or [],
            }
            for q in bank_rows
        ]
        bp_dict = {
            "name": bp_standard.name,
            "subject": bp_standard.subject,
            "total_marks": bp_standard.total_marks,
            "num_units": bp_standard.num_units,
            "unit_marks": bp_standard.unit_marks,
            "difficulty_distribution": bp_standard.difficulty_distribution,
            "marks_distribution": bp_standard.marks_distribution,
            "question_type_distribution": bp_standard.question_type_distribution,
            "required_learning_outcomes": bp_standard.required_learning_outcomes,
            "strict_difficulty": bp_standard.strict_difficulty,
            "strict_question_types": bp_standard.strict_question_types,
            "allow_near_duplicates": bp_standard.allow_near_duplicates,
            "similarity_threshold": bp_standard.similarity_threshold,
        }
        result = generate_balanced_paper(
            bank_dicts,
            bp_dict,
            ai_focus="Balanced conceptual fundamentals, numerical problem solving, and responsible AI",
            use_live_ai=False,
            seed=101,
        )
        rep = result["validation_report"]
        sample_paper = GeneratedPaper(
            title="Mid-Semester Examination – Set A (50 Marks)",
            college_name=bp_standard.college_name,
            department=bp_standard.department,
            subject=bp_standard.subject,
            subject_code=bp_standard.subject_code,
            exam_duration=bp_standard.exam_duration,
            total_marks=bp_standard.total_marks,
            achieved_marks=rep["achieved_marks"],
            instructions=bp_standard.instructions,
            questions_data=result["questions"],
            validation_report=rep,
            generation_trace=result["generation_trace"],
            ai_mode=result["ai_mode"],
            ai_focus="Balanced conceptual fundamentals, numerical problem solving, and responsible AI",
            compliance_score=rep["compliance_score"],
            status=rep["overall_status"],
            blueprint_id=bp_standard.id,
            owner_id=teacher.id,
        )
        db.add(sample_paper)
        db.commit()
