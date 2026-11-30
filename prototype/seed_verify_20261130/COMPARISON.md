# 新种子核验

目录：`prototype/seed_verify_20261130/`。规则在看本目录的在线结果之前已经写死。正式日志没有被这个脚本改写。

## 八智能体（新注入种子，n = 30）
- [INCOMPLETE] 成功率不分、浪费分开、门控 token 更高
  缺少完整无错误的 30 局：leaseonly, prap, orch, noproto, promptfix

## 拓扑 T2/C4 后加基线（确定性注入，n = 30）
- [INCOMPLETE] 仅租约与无协议都高完成，提示词更低
  三臂尚未各有 30 局无错误记录

## 门控加再分配（与本次八智能体同一注入种子）
- [INCOMPLETE] 两智能体高完成且浪费接近 0
  不足 30 局
- [INCOMPLETE] 不能同时高于编排器且把浪费压到接近 0
  组合臂或本次编排器不足 30 局

## 设计文件（n = 100；计划失误 n = 10）
- [INCOMPLETE] 门控隔离且几乎不完成，仅租约大多完成
  观测偏置两臂未满 n=100
- [INCOMPLETE] 两条恢复臂都完成且无错误发布
  恢复臂未满 n=100
- [INCOMPLETE] 门控不拒绝计划失误，两臂都几乎不完成
  计划失误未满 n=10

## R2 发布时几何约束（每条件 n = 10）
- [INCOMPLETE] P 挡住错误发布但不完成；O 约束不触发
  六个臂尚未各满 10 局

## 自然读数
- [INCOMPLETE] 主终点读错仍很少（≤ 5/100）
  没有 stage_a.jsonl
- [INCOMPLETE] 首读错仍为 0（不引用检出率）
  阶段 B 未满 30 局

## 离线仪器（新 fuzzer 种子 10000–10399）
- [HOLDS] 种子 10000–10399、各 300 事件、max_hold 关闭与 50 都零违反
  见 offline/fuzz_seeds_10000_10399.log

## 总结
已经跑完的条目里，没有一条事先写明的结论被推翻。还没跑完：scale8、t2c4、combo-t2c4、combo-scale8、design-gate、design-recovery、planslip、constraint、natural-a、natural-b。
成立 1，改变 0，未完成 10。
