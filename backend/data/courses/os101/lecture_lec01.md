# What is an Operating System?

## Executive Summary
This lecture introduces the fundamental concepts, necessity, and formal definition of an Operating System (OS). Rather than approaching the topic strictly from a theoretical definition, the discussion begins by analyzing system behavior in the complete absence of an operating system. Without an OS, computer systems suffer from unmediated resource hijacking, extreme application code bloat due to the manual reimplementation of hardware management routines, and fatal security vulnerabilities stemming from a lack of memory isolation. 

The lecture methodically establishes the primary responsibilities of an OS: acting as an **arbitrator/resource manager**, serving as an **interface** between applications and raw hardware, providing **abstraction** to conceal underlying hardware complexities, and enforcing **isolation and protection** across concurrent programs.

---

## Core Topics & Definitions

### 1. Operating System (OS) [16:54]
An Operating System is a specialized software program that manages all underlying hardware and software resources of a computer system. It creates an abstract environment allowing users and developers to execute programs in a convenient, secure, and efficient manner by:
1. Hiding the physical complexity of underlying hardware (abstraction).
2. Arbitrating and allocating finite computing resources among competing tasks (resource management).

### 2. Resource Management & Arbitration [03:28]
The mechanism by which the operating system allocates, controls, and schedules physical components—such as the Central Processing Unit (CPU), Random Access Memory (RAM), Graphical Processing Unit (GPU), and storage drives—preventing any single application from monopolizing or exhausting system capacity.

### 3. Interface Layer [05:03]
A mediator situated between user applications and the physical hardware. Direct hardware access by user applications is restricted; all interactions must pass through this intermediate administrative layer.

### 4. Hardware Abstraction [07:10, 14:35]
The decoupling of high-level application logic from low-level physical implementation details. The OS hides disk block addressing, sector layout, and physical memory indexing behind standardized programming interfaces (e.g., standard allocation routines).

### 5. Isolation and Memory Protection [11:35]
The enforcement of distinct, non-overlapping logical boundaries in primary memory. This guarantees that one process cannot inspect, corrupt, or overwrite the state or memory space of another concurrent process.

### 6. The DRY Principle (Don't Repeat Yourself) [09:39]
A core software engineering principle asserting that every distinct piece of system logic or functionality must have a single, unambiguous representation within a system. In systems design, low-level hardware routines must reside centrally inside the OS rather than being redundantly duplicated across individual application binaries.

---

## Detailed Explanations & Walkthroughs

### Scenario Analysis: Computing Without an Operating System [01:28]
Consider a minimalistic computing system comprising four essential hardware resources:
* **CPU** (Computation)
* **Memory / RAM** (Volatile working state)
* **GPU** (Graphical processing)
* **Disk / Storage** (Persistent state)

```
+-------------------------------------------------------+
|                 Without Operating System              |
+-------------------------------------------------------+
|  Application A (e.g., TikTok)                         |
|  --> Seizes 100% CPU, Memory, GPU, Disk               |
|                                                       |
|  Application B (e.g., PUBG)                           |
|  --> Denied all resources; System hangs / crashes     |
+-------------------------------------------------------+
```

1. **Unregulated Resource Monopolization:** If Application $A$ is launched in a bare-metal environment devoid of an OS, it directly queries and monopolizes the underlying hardware. Lacking an arbiter, Application $A$ consumes or reserves $100\%$ of the system's execution bandwidth and capacity.
2. **Starvation of Concurrent Tasks:** If a user attempts to concurrently launch Application $B$, Application $B$ cannot allocate the necessary state space or execution cycles. The system freezes or fails to launch the second program, despite the physical hardware having sufficient aggregated capacity to support both workloads.
3. **The OS as an Arbiter:** Introducing an operating system interposes an arbitration layer. The OS actively partitions capacity based on priority and workload:
   * Application $A$: Allocated $5\%$ CPU, $10\%$ Memory, $12\%$ GPU.
   * Application $B$: Allocated $50\%$ CPU, $50\%$ Memory, $60\%$ GPU.
   * Balance: Retained dynamically for other tasks and system overhead.

---

### The Intermediary Role: OS as an Interface (The Banking Analogy) [05:03]

```
+---------------+        Intermediary Layer         +------------------+
| User / Client |  --->  [ Bank Teller / OS ]  ---> | Vault / Hardware |
| (Application) |  <---  [ Interface/Control]  <--- | (CPU, RAM, Disk) |
+---------------+                                   +------------------+
```

To illustrate why direct access to raw resources is denied to user programs, consider the operational model of a bank:
* **The Customer:** Represents an individual application (e.g., a media player or game).
* **The Vault (Cash Reserves):** Represents the raw hardware (CPU, registers, physical RAM).
* **The Bank Teller:** Represents the Operating System.

A customer does not physically enter the vault to extract cash; doing so invites anarchy, unauthorized modifications, and catastrophic loss of integrity. Instead, the customer submits a structured slip (request) to the teller. The teller verifies permissions, retrieves the funds securely, and presents them to the customer. 

The OS functions identically: user-space applications never manipulate physical address lines or raw storage platters directly. They submit structured requests to the OS interface, which inspects and executes the operation on the hardware on their behalf.

---

### Hardware Abstraction and Prevention of Code Bloat [07:10]
When developers request heap memory in high-level languages (e.g., via `malloc()` in C or `new` in C++), they issue an abstracted request:

```c
// High-level memory allocation request
void *ptr = malloc(10 * sizeof(char));
```

The application does not specify physical sector addresses, bus cycles, or page offsets.

#### Without an OS:
* Every individual software program must package its own complete driver and memory management suite.
* The application developer must write explicit logic to manage physical memory addresses, device bus communication, and scheduling.
* A minimal application of $50\text{ MB}$ would require an additional $700\text{ MB to } 800\text{ MB}$ of redundant hardware-management boilerplate.
* **Violation of the DRY Principle [09:39]:** The exact same hardware management logic is duplicated inside every application binary installed on the device.

#### With an OS:
* Low-level device drivers and memory allocation algorithms exist strictly once, within the operating system codebase.
* User applications remain lean, focused strictly on domain-specific logic.

---

### Security and Integrity: Memory Isolation and Protection [11:35]
In a multi-process environment, programs reside concurrently in primary memory.

```
Without Isolation (Unprotected Space):
[ Process A Memory Space ] <--- [ Malicious / Errant Write from Process B ]
                                (Memory Corruption / Security Breach)

With OS Isolation (Protected Segments):
+-------------------------+-------------------------+
| Process A Address Space | Process B Address Space |
|   [Logical Boundary]    |   [Logical Boundary]    |
+-------------------------+-------------------------+
        ^                             ^
        |                             |
        +------ Enforced by OS -------+
```

1. **State Overwrite Vulnerability:** If physical memory addresses are accessible by any running process, one program can intentionally or inadvertently overwrite the memory cells allocated to another program. 
   * *Example:* If Process $B$ tracks a critical variable (e.g., character health $= 100\%$), an errant or malicious pointer write from Process $A$ into Process $B$'s space could overwrite that value to $0\%$, triggering an immediate application termination or state corruption.
2. **Enforcing Distinct Memory Partitions:** The OS establishes strictly segmented address ranges for every running application. Process $A$ is restricted to range $[0, X)$ and Process $B$ to $[X, Y)$. The OS ensures that Process $A$ cannot reference, read, or mutate the contents of $[X, Y)$, preserving software stability and data confidentiality.

---

## Mathematical Formulations & Key Formulas

### 1. Resource Partition Constraint
Let total system capacity for a given hardware component $k$ (e.g., CPU bandwidth, RAM capacity) be defined as $R_k^{\text{total}}$. For $n$ concurrently executing applications, the arbitrator enforces that the sum of all allocated resources $r_{i,k}$ plus the unallocated margin $\epsilon$ does not exceed total physical capacity:

$$\sum_{i=1}^{n} r_{i,k} + \epsilon \le R_k^{\text{total}}, \quad \text{where } r_{i,k} \ge 0, \; \epsilon \ge 0$$

### 2. Disjoint Address Space Allocation (Memory Isolation)
Let the memory space assigned to process $P_i$ be denoted by an interval of logical addresses $\mathcal{M}(P_i) = [\text{Base}_i, \text{Limit}_i)$. To guarantee memory protection and complete isolation across $n$ active processes, the pairwise intersection of assigned address ranges must equal the empty set:

$$\mathcal{M}(P_i) \cap \mathcal{M}(P_j) = \emptyset, \quad \forall \; i \ne j$$

---

## Practical Examples & Applications

* **Dynamic Resource Partitioning:** Running high-demand graphics applications alongside background communication services. The OS dynamically provides minimal baseline execution cycles to background tasks while reserving the majority of GPU/CPU resources for foreground interactive programs.
* **Standardized Dynamic Allocation (`malloc` / `new`):** The developer calls `malloc(bytes)`. The operating system parses free block lists, identifies suitable physical memory pages, updates page tables, and returns a virtual pointer, completely masking hardware-level page allocation routines from the developer.
* **Process Boundary Faults:** If an application issues a pointer write outside its assigned logical boundaries, the OS intervenes, flags a memory access violation, and terminates the offending application while keeping neighboring applications running unaffected.

---

## Review Questions & Key Takeaways

### Key Takeaways
1. **Absence of OS Leads to Chaos:** Without an OS, computer systems suffer from hardware monopolization, code duplication, and absolute vulnerability to memory corruption.
2. **Pillars of Operating Systems:**
   * **Resource Management (Arbitration):** Fair and balanced distribution of finite physical resources.
   * **Interface:** Single, controlled gateway to physical execution units.
   * **Abstraction:** Hiding low-level hardware intricacies from software developers.
   * **Protection & Isolation:** Guaranteeing processes cannot interfere with or corrupt each other's execution states.
3. **Exclusive Hardware Control:** The operating system retains sole, privileged ownership over hardware access.

### Review Questions
1. Why does running applications directly on bare hardware violate the Don't Repeat Yourself (DRY) principle of software engineering?
2. What failure mode occurs when two independent programs share a non-isolated, single physical memory space?
3. Using the bank analogy, identify the computing equivalents of the customer, the bank teller, and the cash vault.
4. How does the abstraction mechanism of an OS affect the overall binary size and development complexity of user-level applications?

---

## Action Items & Next Steps

* **Assigned Readings & Tasks:** None explicitly assigned in this lecture.
* **Feedback Request:** Viewers are asked to leave qualitative feedback and improvement recommendations in the comments section for the upcoming lectures in the series.