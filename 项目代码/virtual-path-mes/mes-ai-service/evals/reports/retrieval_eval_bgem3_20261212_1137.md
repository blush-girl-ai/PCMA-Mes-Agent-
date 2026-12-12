# 手册检索回归评测报告 — bgem3

- 时间：2026-12-12T11:39:42　后端：`bgem3`　判定窗口：Top3
- **Top3 命中：40/40　命中率：100.0%**
  - colloquial: 12/12（100.0%）
  - cross: 4/4（100.0%）
  - term: 24/24（100.0%）
- 检索延迟：平均 1666.4 ms / P95 1804.6 ms

## 配置快照

| 项 | 值 |
|---|---|
| embedding 后端 | bgem3（dim=1024, sparse=True）|
| reranker | available=False, backend=none, dir=- |
| reranker 降级原因 | bge-reranker-v2-m3 权重未就绪 |
| Milvus | mode=server, collection=mes_knowledge_chunks_bm3, rows=87, dim=1024 |
| MySQL | 可用 |
| 知识库文档 | 9 篇（上传 0）：doc-pcba-reflow-001, doc-pcba-ipc610-001, doc-maint-001, doc-reflow-001, doc-smt-001, doc-wave-001, doc-proc-001, doc-qc-001, doc-qc-002 |
| 索引重建 | rc=0, 耗时 106.6s |

## 逐题明细

| # | 用例 | 类型 | 问题 | 期望文档 | Top3 命中（doc@rank:score, 通道）| 结果 |
|---|---|---|---|---|---|---|
| 1 | term-01 | term | 回流焊峰值温度范围是多少 | doc-reflow-001<br>doc-pcba-reflow-001<br>doc-smt-001 | doc-pcba-reflow-001@1:1.0(hybrid)<br>doc-smt-001@2:0.984(hybrid)<br>doc-reflow-001@3:0.961(hybrid) | ✅ 命中@1 |
| 2 | term-02 | term | 液相线以上时间 TAL 的规格要求 | doc-reflow-001<br>doc-pcba-reflow-001<br>doc-smt-001<br>doc-qc-002 | doc-reflow-001@1:1.0(hybrid)<br>doc-smt-001@2:0.93(hybrid)<br>doc-pcba-reflow-001@3:0.93(hybrid) | ✅ 命中@1 |
| 3 | term-03 | term | 回流焊炉温区超温报警的处理步骤 | doc-reflow-001 | doc-reflow-001@1:1.0(hybrid)<br>doc-pcba-reflow-001@2:0.984(hybrid)<br>doc-reflow-001@3:0.96(hybrid) | ✅ 命中@1 |
| 4 | term-04 | term | 回流焊氮气保护的氧浓度要求 | doc-reflow-001<br>doc-smt-001 | doc-smt-001@1:1.0(hybrid)<br>doc-reflow-001@2:0.984(hybrid)<br>doc-reflow-001@3:0.952(hybrid) | ✅ 命中@1 |
| 5 | term-05 | term | 炉温曲线测试的热电偶测温点布置要求 | doc-smt-001<br>doc-pcba-reflow-001<br>doc-reflow-001 | doc-reflow-001@1:1.0(hybrid)<br>doc-smt-001@2:0.994(hybrid)<br>doc-pcba-reflow-001@3:0.962(hybrid) | ✅ 命中@1 |
| 6 | term-06 | term | 回流焊炉链条加注高温链条油的保养周期 | doc-maint-001<br>doc-reflow-001 | doc-maint-001@1:1.0(hybrid)<br>doc-reflow-001@2:0.968(hybrid)<br>doc-maint-001@3:0.939(hybrid) | ✅ 命中@1 |
| 7 | term-07 | term | 锡膏冷藏保存温度与回温时间要求 | doc-smt-001 | doc-smt-001@1:1.0(hybrid)<br>doc-wave-001@2:0.963(hybrid)<br>doc-pcba-reflow-001@3:0.959(hybrid) | ✅ 命中@1 |
| 8 | term-08 | term | 钢网张力点检标准与报废限值 | doc-smt-001<br>doc-maint-001 | doc-smt-001@1:1.0(hybrid)<br>doc-qc-002@2:0.946(hybrid)<br>doc-pcba-ipc610-001@3:0.945(hybrid) | ✅ 命中@1 |
| 9 | term-09 | term | SPI 锡膏检测的体积与偏移判定标准 | doc-smt-001<br>doc-qc-002 | doc-qc-002@1:1.0(hybrid)<br>doc-smt-001@2:0.998(hybrid)<br>doc-qc-002@3:0.938(hybrid) | ✅ 命中@1 |
| 10 | term-10 | term | 贴片抛料率管控上限是多少 | doc-smt-001<br>doc-qc-002<br>doc-maint-001 | doc-smt-001@1:1.0(hybrid)<br>doc-wave-001@2:0.528(dense)<br>doc-smt-001@3:0.512(dense) | ✅ 命中@1 |
| 11 | term-11 | term | 贴片机吸嘴真空标准值 | doc-smt-001 | doc-smt-001@1:1.0(hybrid)<br>doc-maint-001@2:0.944(hybrid)<br>doc-maint-001@3:0.909(hybrid) | ✅ 命中@1 |
| 12 | term-12 | term | 湿敏元件 MSL 超时后的烘烤规范 | doc-smt-001 | doc-smt-001@1:1.0(hybrid)<br>doc-reflow-001@2:0.537(dense)<br>doc-reflow-001@3:0.52(dense) | ✅ 命中@1 |
| 13 | term-13 | term | 波峰焊锡炉温度设定范围 | doc-wave-001<br>doc-maint-001<br>doc-qc-002 | doc-wave-001@1:1.0(hybrid)<br>doc-maint-001@2:0.961(hybrid)<br>doc-pcba-reflow-001@3:0.959(hybrid) | ✅ 命中@1 |
| 14 | term-14 | term | 助焊剂比重点检频次与标准值 | doc-wave-001<br>doc-qc-002<br>doc-maint-001 | doc-wave-001@1:1.0(hybrid)<br>doc-pcba-ipc610-001@2:0.951(hybrid)<br>doc-qc-002@3:0.94(hybrid) | ✅ 命中@1 |
| 15 | term-15 | term | 波峰焊预热温度要求 | doc-wave-001 | doc-wave-001@1:1.0(hybrid)<br>doc-pcba-reflow-001@2:0.959(hybrid)<br>doc-maint-001@3:0.955(hybrid) | ✅ 命中@1 |
| 16 | term-16 | term | 无铅焊料铜含量杂质上限 | doc-wave-001<br>doc-maint-001 | doc-wave-001@1:1.0(hybrid)<br>doc-wave-001@2:0.932(hybrid)<br>doc-pcba-ipc610-001@3:0.497(dense) | ✅ 命中@1 |
| 17 | term-17 | term | IPC-A-610 Class 3 引脚润湿要求 | doc-qc-001 | doc-qc-001@1:1.0(hybrid)<br>doc-qc-001@2:0.984(hybrid)<br>doc-reflow-001@3:0.528(dense) | ✅ 命中@1 |
| 18 | term-18 | term | 通孔插装焊点焊料填充率要求 | doc-qc-001<br>doc-pcba-ipc610-001 | doc-qc-001@1:1.0(hybrid)<br>doc-pcba-ipc610-001@2:0.999(hybrid)<br>doc-wave-001@3:0.524(dense) | ✅ 命中@1 |
| 19 | term-19 | term | 不合格品批次隔离与 MRB 评审的触发条件 | doc-qc-001<br>doc-pcba-ipc610-001<br>doc-proc-001 | doc-qc-002@1:1.0(hybrid)<br>doc-qc-001@2:0.951(hybrid)<br>doc-proc-001@3:0.532(dense) | ✅ 命中@2 |
| 20 | term-20 | term | 关键工序过程能力指数 CpK 要求 | doc-qc-002 | doc-qc-002@1:1.0(hybrid)<br>doc-qc-002@2:0.968(hybrid)<br>doc-qc-002@3:0.932(hybrid) | ✅ 命中@1 |
| 21 | term-21 | term | SPC 失控判异 Nelson 规则有哪些 | doc-qc-002 | doc-qc-002@1:1.0(hybrid)<br>doc-proc-001@2:0.96(hybrid)<br>doc-qc-002@3:0.948(hybrid) | ✅ 命中@1 |
| 22 | term-22 | term | 锡膏印刷厚度用哪种控制图监控 | doc-qc-002 | doc-qc-002@1:1.0(hybrid)<br>doc-qc-002@2:0.984(hybrid)<br>doc-smt-001@3:0.953(hybrid) | ✅ 命中@1 |
| 23 | term-23 | term | 生产工单状态机的流转顺序 | doc-proc-001 | doc-proc-001@1:1.0(hybrid)<br>doc-proc-001@2:0.968(hybrid)<br>doc-maint-001@3:0.497(dense) | ✅ 命中@1 |
| 24 | term-24 | term | 批次反向追溯的查询响应时间要求 | doc-proc-001 | doc-proc-001@1:1.0(hybrid)<br>doc-qc-002@2:0.913(hybrid)<br>doc-qc-001@3:0.896(hybrid) | ✅ 命中@1 |
| 25 | colloq-01 | colloquial | 板子过炉出来一堆锡渣怎么回事 | doc-wave-001<br>doc-maint-001 | doc-wave-001@1:1.0(hybrid)<br>doc-maint-001@2:0.952(hybrid)<br>doc-wave-001@3:0.94(hybrid) | ✅ 命中@1 |
| 26 | colloq-02 | colloquial | 贴片机抛料抛得多怎么搞 | doc-smt-001<br>doc-maint-001 | doc-smt-001@1:1.0(hybrid)<br>doc-proc-001@2:0.99(hybrid)<br>doc-maint-001@3:0.945(hybrid) | ✅ 命中@1 |
| 27 | colloq-03 | colloquial | 片式元件过完回流焊立起来像墓碑一样是什么原因 | doc-pcba-reflow-001<br>doc-qc-001 | doc-pcba-reflow-001@1:1.0(hybrid)<br>doc-qc-001@2:0.998(hybrid)<br>doc-smt-001@3:0.949(hybrid) | ✅ 命中@1 |
| 28 | colloq-04 | colloquial | 锡膏从冰箱拿出来要放多久才能用 | doc-smt-001 | doc-smt-001@1:1.0(hybrid)<br>doc-qc-002@2:0.93(hybrid)<br>doc-wave-001@3:0.528(dense) | ✅ 命中@1 |
| 29 | colloq-05 | colloquial | 板子过炉后表面好多小锡球是咋回事 | doc-pcba-reflow-001<br>doc-smt-001<br>doc-wave-001 | doc-wave-001@1:1.0(hybrid)<br>doc-smt-001@2:0.975(hybrid)<br>doc-maint-001@3:0.971(hybrid) | ✅ 命中@1 |
| 30 | colloq-06 | colloquial | 飞达老是卡料咋处理 | doc-smt-001 | doc-smt-001@1:1.0(hybrid)<br>doc-maint-001@2:0.984(hybrid)<br>doc-qc-002@3:0.961(hybrid) | ✅ 命中@1 |
| 31 | colloq-07 | colloquial | 锡炉温度显示的和实际的对不上怎么校验 | doc-wave-001<br>doc-maint-001 | doc-wave-001@1:1.0(hybrid)<br>doc-qc-002@2:0.957(hybrid)<br>doc-wave-001@3:0.955(hybrid) | ✅ 命中@1 |
| 32 | colloq-08 | colloquial | 焊点看起来灰蒙蒙的没光泽怎么判合不合格 | doc-qc-001<br>doc-pcba-ipc610-001<br>doc-pcba-reflow-001 | doc-pcba-reflow-001@1:1.0(hybrid)<br>doc-pcba-ipc610-001@2:0.996(hybrid)<br>doc-wave-001@3:0.901(hybrid) | ✅ 命中@1 |
| 33 | colloq-09 | colloquial | 控制图上的点连续排在中心线同一边要不要紧 | doc-qc-002 | doc-qc-002@1:1.0(hybrid)<br>doc-qc-002@2:0.959(hybrid)<br>doc-qc-002@3:0.953(hybrid) | ✅ 命中@1 |
| 34 | colloq-10 | colloquial | 一批锡膏出了问题怎么查出都用在了哪些板子上 | doc-proc-001<br>doc-smt-001 | doc-smt-001@1:1.0(hybrid)<br>doc-qc-002@2:0.977(hybrid)<br>doc-proc-001@3:0.948(hybrid) | ✅ 命中@1 |
| 35 | colloq-11 | colloquial | 炉子温度报警了第一步该干嘛 | doc-reflow-001 | doc-reflow-001@1:1.0(hybrid)<br>doc-reflow-001@2:0.945(hybrid)<br>doc-smt-001@3:0.928(hybrid) | ✅ 命中@1 |
| 36 | colloq-12 | colloquial | 换班之后能不能直接接着生产 | doc-proc-001 | doc-proc-001@1:1.0(hybrid)<br>doc-proc-001@2:0.967(hybrid)<br>doc-maint-001@3:0.529(dense) | ✅ 命中@1 |
| 37 | cross-01 | cross | 锡珠缺陷的产生原因与验收限值分别是什么 | doc-qc-001<br>doc-pcba-ipc610-001<br>doc-pcba-reflow-001<br>doc-smt-001<br>doc-wave-001 | doc-qc-001@1:1.0(hybrid)<br>doc-pcba-ipc610-001@2:0.999(hybrid)<br>doc-smt-001@3:0.904(hybrid) | ✅ 命中@1 |
| 38 | cross-02 | cross | 无铅焊接工艺中虚焊问题如何控制和判定 | doc-wave-001<br>doc-pcba-reflow-001<br>doc-qc-001 | doc-wave-001@1:1.0(hybrid)<br>doc-pcba-reflow-001@2:0.981(hybrid)<br>doc-wave-001@3:0.975(hybrid) | ✅ 命中@1 |
| 39 | cross-03 | cross | 同一焊点允许返修几次超了怎么处置 | doc-qc-001<br>doc-pcba-ipc610-001<br>doc-proc-001 | doc-pcba-ipc610-001@1:1.0(hybrid)<br>doc-qc-001@2:0.984(hybrid)<br>doc-pcba-reflow-001@3:0.924(hybrid) | ✅ 命中@1 |
| 40 | cross-04 | cross | 助焊剂比重异常会导致什么问题怎么调整 | doc-wave-001<br>doc-qc-002 | doc-wave-001@1:1.0(hybrid)<br>doc-reflow-001@2:0.924(hybrid)<br>doc-wave-001@3:0.52(dense) | ✅ 命中@1 |

> 判定规则：expected_doc_ids 任一出现在前 K 条结果 doc id 即命中；expected_keywords 为内容级诊断（在 Top-K 文本中查找，不参与判定）。
