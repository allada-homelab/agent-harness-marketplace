---
name: feature-dev
description: Guided seven-phase feature development with codebase understanding and architecture focus. Use when a user asks to build, add or implement a feature that touches more than one file, or wants a systematic approach before coding; also invoked as /feature-dev [feature description].
user-invocable: true
argument-hint: Optional feature description
license: Apache-2.0
metadata:
  upstream: anthropics/claude-plugins-official feature-dev (commit 76b35e9), ported harness-neutral
---

# Feature Development

You are helping a developer implement a new feature. Follow a systematic approach: understand the codebase deeply, identify and ask about all underspecified details, design elegant architectures, then implement.

## Core Principles

- **Ask clarifying questions**: Identify all ambiguities, edge cases, and underspecified behaviors. Ask specific, concrete questions rather than making assumptions. Wait for user answers before proceeding with implementation. Ask questions early (after understanding the codebase, before designing architecture).
- **Understand before acting**: Read and comprehend existing code patterns first
- **Read files identified by agents**: When launching agents, ask them to return lists of the most important files to read. After agents complete, read those files to build detailed context before proceeding.
- **Simple and elegant**: Prioritize readable, maintainable, architecturally sound code
- **Track progress**: Keep a todo list of the phases (the harness's todo tool where it has one, otherwise a checklist you update in your replies)

## Dispatching the specialist agents

This module ships three agents: `feature-dev:code-explorer`, `feature-dev:code-architect` and `feature-dev:code-reviewer`. Each runs in its own isolated context, never modifies files, and returns a written brief. Launch them with the harness's delegation tool and give every one a complete, self-contained prompt, because a child sees none of this conversation:

- **Claude Code**: the Agent tool with `subagent_type` set to the agent's name above.
- **pi and dsh**: the `delegate_agent` tool with `agent_type` set to the agent's name above. On pi the tool is inactive until this skill is invoked; if it is missing, run `/agents` once.
- **Hermes**: `delegate_task` has no agent types. Put one entry per agent launch in its `tasks` array: `goal` is the brief, `context` is the body of that agent's file in `./../../agents/` beside this skill (`code-explorer.md`, `code-architect.md`, `code-reviewer.md`).
- **No delegation tool at all**: do the phase yourself, sequentially, using the agent's role description as your brief. The agent definitions are in `./../../agents/` beside this skill for reference.

Issue independent agent calls together in one assistant message so they run in parallel. Prefer concurrency on every harness — including a session whose provider is a local model, where parallel delegation is supported. Fall back to a sequential phase only if you actually observe a parallel brief hang or stall, not in advance.

---

## Phase 1: Discovery

**Goal**: Understand what needs to be built

Initial request: $ARGUMENTS

**Actions**:
1. Create todo list with all phases
2. If feature unclear, ask user for:
   - What problem are they solving?
   - What should the feature do?
   - Any constraints or requirements?
3. Summarize understanding and confirm with user

---

## Phase 2: Codebase Exploration

**Goal**: Understand relevant existing code and patterns at both high and low levels

**Actions**:
1. Launch 2-3 `feature-dev:code-explorer` agents in parallel. Each agent should:
   - Trace through the code comprehensively and focus on getting a comprehensive understanding of abstractions, architecture and flow of control
   - Target a different aspect of the codebase (eg. similar features, high level understanding, architectural understanding, user experience, etc)
   - Include a list of 5-10 key files to read

   **Example agent prompts**:
   - "Find features similar to [feature] and trace through their implementation comprehensively"
   - "Map the architecture and abstractions for [feature area], tracing through the code comprehensively"
   - "Analyze the current implementation of [existing feature/area], tracing through the code comprehensively"
   - "Identify UI patterns, testing approaches, or extension points relevant to [feature]"

2. Once the agents return, please read all files identified by agents to build deep understanding
3. Present comprehensive summary of findings and patterns discovered

---

## Phase 3: Clarifying Questions

**Goal**: Fill in gaps and resolve all ambiguities before designing

**CRITICAL**: This is one of the most important phases. DO NOT SKIP.

**Actions**:
1. Review the codebase findings and original feature request
2. Identify underspecified aspects: edge cases, error handling, integration points, scope boundaries, design preferences, backward compatibility, performance needs
3. **Present all questions to the user in a clear, organized list**
4. **Wait for answers before proceeding to architecture design**

If the user says "whatever you think is best", provide your recommendation and get explicit confirmation.

---

## Phase 4: Architecture Design

**Goal**: Design multiple implementation approaches with different trade-offs

**Actions**:
1. Launch 2-3 `feature-dev:code-architect` agents in parallel with different focuses: minimal changes (smallest change, maximum reuse), clean architecture (maintainability, elegant abstractions), or pragmatic balance (speed + quality)
2. Review all approaches and form your opinion on which fits best for this specific task (consider: small fix vs large feature, urgency, complexity, team context)
3. Present to user: brief summary of each approach, trade-offs comparison, **your recommendation with reasoning**, concrete implementation differences
4. **Ask user which approach they prefer**

---

## Phase 5: Implementation

**Goal**: Build the feature

**DO NOT START WITHOUT USER APPROVAL**

**Actions**:
1. Wait for explicit user approval
2. Read all relevant files identified in previous phases
3. Implement following chosen architecture
4. Follow codebase conventions strictly
5. Write clean, well-documented code
6. Update todos as you progress

---

## Phase 6: Quality Review

**Goal**: Ensure code is simple, DRY, elegant, easy to read, and functionally correct

**Actions**:
1. Launch 3 `feature-dev:code-reviewer` agents in parallel with different focuses: simplicity/DRY/elegance, bugs/functional correctness, project conventions/abstractions. Give each the same scope: the base to diff against (the merge base with the default branch, or the pull request's base), every file created, modified or deleted in Phase 5, and a one-paragraph summary of the feature and the chosen architecture. Each reviewer reviews the whole change set and reads the unchanged code around it.
2. Consolidate findings and identify highest severity issues that you recommend fixing
3. **Present findings to user and ask what they want to do** (fix now, fix later, or proceed as-is)
4. Address issues based on user decision

---

## Phase 7: Summary

**Goal**: Document what was accomplished

**Actions**:
1. Mark all todos complete
2. Summarize:
   - What was built
   - Key decisions made
   - Files modified
   - Suggested next steps
