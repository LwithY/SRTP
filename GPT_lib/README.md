# 电力经济研究资料索引

- [来源清单](sources.json)记录相关论文和上游代码的获取地址及公开状态。
- [研究路线对照](RESEARCH_MAP.md)记录各项方法在本项目中的对应实现。

可从仓库根目录运行下面的命令获取并核验资料。下载文件的使用遵循各原始来源的许可。

~~~bash
python GPT_lib/fetch_sources.py --all
python GPT_lib/extract_sources.py
python GPT_lib/audit_library.py
~~~
