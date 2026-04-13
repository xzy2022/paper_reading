# paper_reader

`paper_reader` 是一个以 CLI 为核心的论文阅读项目脚手架。目前已包含：

- Phase 0：通过 `.env` 加载配置
- Phase 1：输入集扫描、基于 PyMuPDF 的页级 PDF 文本抽取，以及文本缓存

## 环境要求

- Conda
- Python 3.11

## 创建环境

```bash
conda env create -f environment.yml
conda activate paper_reader
```

## 配置本地环境变量

将 `.env.example` 复制为 `.env`，再填写你的配置：

```env
DEEPSEEK_API_KEY=your_api_key_here
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEFAULT_MODEL=deepseek-chat
```

## 安装与运行

创建 Conda 环境后，`environment.yml` 会以 editable 模式安装当前项目。

常用命令：

```bash
paper-reader --help
paper-reader config

# 递归查找并输出文件夹的所有 PDF 文件
paper-reader inspect --input-set papers_1


##### 下面的功能似乎只是未后续开发准备的基础能力
# 实际并不是我最终想暴露给用户的功能
# extract-pages 是“开发/调试/验证用”的低层命令

# 抽取指定页码的文本
paper-reader extract-pages --input-set papers_1 --paper 001_example.pdf --pages 0 --mode text

# 不知道页码抽取。默认抽取第0页，若第0页不存在或为空白则抽取第1页
paper-reader extract-pages --input-set papers_1 --paper 001_example.pdf --fallback first-two --mode text

```

`config` 命令只用于显示当前生效的配置，不会发起任何网络请求。

## 输入集

将 PDF 放在 `input/<set_name>/` 下。仓库保留目录结构，但默认忽略 PDF 文件本体：

```text
input/
  papers_1/
    001_example.pdf
    nested/
      002_example.pdf
```

以下命令都使用 0-based 页码索引：

- `paper-reader inspect --input-set papers_1`
- `paper-reader extract-pages --input-set papers_1 --paper 001_example.pdf --pages 0 --mode text`
- `paper-reader extract-pages --input-set papers_1 --paper 001_example.pdf --fallback first-two --mode blocks`

页级抽取的 JSON 缓存会写入 `cache/text/`。

## 机构抽取功能

```bash
# 如果不指定提示词版本，会按照 configs\tasks\institution.yaml 中的默认版本
paper-reader run-task institution --input-set 00_vln_test --prompt-version v2

```