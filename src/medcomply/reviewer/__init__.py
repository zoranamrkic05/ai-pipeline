"""Claude review agent – neuronski deo neurosimboličkog pipeline-a.

Agent pregleda diff po checklist-u (iz projekta i frameworka) i beleži nalaz kao dokaz
(ai.review_recorded). Agent SAVETUJE: merge blokiraju deterministične provere i čovek, ne model.
Pre slanja diff prolazi guard rail: tajne ili lični podaci → diff se ne šalje spoljnom AI-u.
"""
