# Related work
RouteLLM learns model choice from preference data. FrugalGPT explores cost-conscious cascades. NeuroRoute applies a similar cost-quality objective to whole computation graphs, including tools and retrieval. [RouteLLM](https://arxiv.org/abs/2406.18665) · [FrugalGPT](https://arxiv.org/abs/2305.05176)

Parrot exploits explicit dataflow for model serving. NeuroRoute keeps dependency contracts explicit and targets application-level routing. Switch Transformers routes internally among experts, illustrating adaptive computation at a different granularity. Test-time scaling motivates extra work only where it has a plausible benefit. [Parrot](https://www.usenix.org/conference/osdi24/presentation/lin-chaofan) · [Switch Transformers](https://arxiv.org/abs/2101.03961) · [Test-time compute](https://arxiv.org/abs/2408.03314)

RAG motivates attaching retrieved evidence to generation. ReAct explores interleaving action and generation, while NeuroRoute authorizes actions independently of model text. [RAG](https://arxiv.org/abs/2005.11401) · [ReAct](https://arxiv.org/abs/2210.03629)

Calibration, selective classification and model judging motivate reporting coverage and adjudication separately from confidence. Start with observable evidence and abstention. [Calibration](https://arxiv.org/abs/1706.04599) · [Selective classification](https://arxiv.org/abs/1705.08500) · [LLM-as-judge](https://arxiv.org/abs/2306.05685)
