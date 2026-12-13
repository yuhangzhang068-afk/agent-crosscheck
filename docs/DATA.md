# DATA：合成组学示例包

> 本目录下的产物包 **100% 由脚本生成**，不含任何真实样本、真实测量或真实临床/动物数据。
> 生成脚本：`examples/synth_omics/make_pack.py`（只用 Python 标准库）。

## 1. 怎么生成

```bash
python3 examples/synth_omics/make_pack.py --seed 7 --out .cache/pack_seed7
```

- `--seed`：整数种子，默认 7。所有随机数来自**同一个** `random.Random(seed)` 流，按固定顺序抽取。
- `--out`：输出目录（不存在则创建）。
- **可复现**：同一种子运行两次，两个目录逐字节相同（`diff -r` 无差异）。换种子则数值全部改变。

## 2. 包里有什么

| 文件 | 内容 |
|---|---|
| `report.md` | 9 行中文短报告：1 行标题、1 行空行、1 行说明、**6 句带数字的结论**（第 4–9 行） |
| `claims.json` | 14 条主张（`crosscheck.claims/0.1`）：6 句结论各 2 条（一条读数据文件，一条核对报告文字），外加 1 条文件哈希、1 条表格形状 |
| `manifest.json` | `report.md` 与三个 CSV 的 sha256（`crosscheck.manifest/0.1`） |
| `data/samples.csv` | 样本分组表 |
| `data/abundance.csv` | 特征 × 样本丰度表 |
| `data/de.csv` | 每个特征的 log2FC 与合成 p 值 |

## 3. 字段含义

**`data/samples.csv`**（20 行数据）

| 列 | 含义 |
|---|---|
| `sample` | 样本编号 `S01`–`S20` |
| `group` | 分组：`S01`–`S10` 为 `A`，`S11`–`S20` 为 `B`（每组 10 例） |

**`data/abundance.csv`**（240 行数据 = 12 个特征 × 20 个样本）

| 列 | 含义 |
|---|---|
| `feature` | 特征名 `Taxon_01`–`Taxon_12`（合成名称，不对应任何真实物种） |
| `sample` | 样本编号，与 `samples.csv` 一致 |
| `value` | 丰度值：对数正态分布抽样（`random.lognormvariate`），保留 4 位小数 |

**`data/de.csv`**（12 行数据）

| 列 | 含义 |
|---|---|
| `feature` | 特征名 |
| `log2fc` | `log2( B 组均值 / A 组均值 )`，由 `abundance.csv` 的实际值算出，保留 3 位小数 |
| `pvalue` | **合成值，不是统计检验结果**（见 §4） |

## 4. 合成 p 值说明

`pvalue` 由 `1 / (1 + exp(3·|log2FC| + U(-0.5, 0.5)))` 生成，只随效应量单调变化并带一点噪声。
它**不是** Welch t 检验或任何真实检验的输出，**不能**用于任何统计推断；放在这里只是为了让
`data/de.csv` 看起来像一份差异分析结果表。

## 5. 报告与主张的对应

报告第 4–9 行每句对应两条主张：一条从数据文件取值（`csv_cell` / `sample_n` / `csv_column_mean`），
一条核对报告文字里的数字（`text_number`）。

| 行 | 句子 | 数据主张 | 文字主张 |
|---|---|---|---|
| 4 | 共 20 例样本，其中 A 组 10 例、B 组 10 例。 | `C001` `sample_n`（A 组计数） | `C002` `text_number`（"共 20 例样本"） |
| 5 | Taxon_01 的 log2FC 为 *x*，与 B 组丰度上调相关。 | `C003` `csv_cell`（`asserts_direction=up`） | `C004` `text_number` |
| 6 | Taxon_02 的 log2FC 为 *y*，与 B 组丰度下调相关。 | `C005` `csv_cell`（`asserts_direction=down`） | `C006` `text_number` |
| 7 | Taxon_03 的 log2FC 为 *z*，与组别无明显关联。 | `C007` `csv_cell`（无方向） | `C008` `text_number` |
| 8 | Taxon_01 在全部样本中的平均丰度为 *m1*。 | `C009` `csv_column_mean` | `C010` `text_number` |
| 9 | Taxon_02 在全部样本中的平均丰度为 *m2*。 | `C011` `csv_column_mean` | `C012` `text_number` |

另有两条不绑定句子的文件级主张：`C013` `file_hash`（`data/de.csv` 的 sha256）、`C014` `csv_shape`
（`data/samples.csv` 为 20 行 2 列）。

报告措辞只用"相关 / 关联"，**不含因果词**；方向词（上调 / 下调）与数据的实际符号一致——
生成时对 `Taxon_01`、`Taxon_02`、`Taxon_03` 做了拒绝抽样（分别要求 log2FC ≥ 0.5、≤ −0.5、|log2FC| ≤ 0.2），
所以报告不会与自己的数据自相矛盾。

## 6. 数值约定

- 所有比较容差 `tol = 0.005`。
- `log2FC` 写 3 位小数、丰度写 4 位小数、p 值写 4 位小数；主张里的 `expected` 与 CSV 中的字符串转成浮点后完全一致。
- 文件一律 UTF-8、LF 换行，`manifest.json` 里只记 `report.md` 与三个 CSV 的哈希（不含 `claims.json`）。
