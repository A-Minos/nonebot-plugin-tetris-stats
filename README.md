<div align="center">

<p align="center">
  <img src="img/logo.svg" width="200" height="200" alt="logo" title="Tetris Stats"></a>
</p>

# Tetris Stats

✨ 一款基于 [NoneBot2](https://github.com/nonebot/nonebot2) 的用于查询 Tetris 相关游戏玩家数据的插件 ✨

</div>

<p align="center">
<a href="https://github.com/shoucandanghehe/nonebot-plugin-tetris-stats/blob/main/LICENSE">
  <img
    src="https://img.shields.io/github/license/shoucandanghehe/nonebot-plugin-tetris-stats"
    alt="License"
  />
</a>
<a href="https://www.python.org/">
  <img
    src="https://img.shields.io/badge/Python-3.11+-blue"
    alt="Python"
  />
</a>
<a href="https://pypi.python.org/pypi/nonebot-plugin-tetris-stats">
  <img
    src="https://img.shields.io/pypi/v/nonebot-plugin-tetris-stats"
    alt="PyPi"
  />
</a>
<a href="https://github.com/charliermarsh/ruff">
  <img
    src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/charliermarsh/ruff/main/assets/badge/v1.json"
    alt="Ruff"
  />
</a>
<a href="https://gitmoji.dev">
  <img
    src="https://img.shields.io/badge/gitmoji-%20😜%20😍-FFDD67.svg?style=flat-square"
    alt="Gitmoji"
  />
</a>
<a href="https://wakatime.com/badge/user/138b2226-8e02-42be-b99d-35c05198836f/project/e26c7985-a236-4e76-90a6-a72f71d305ef">
    <img 
        src="https://wakatime.com/badge/user/138b2226-8e02-42be-b99d-35c05198836f/project/e26c7985-a236-4e76-90a6-a72f71d305ef.svg"
        alt="wakatime"
    />
</a>
</p>

## ✨ 目前支持的游戏

- [TETR.IO](https://tetr.io/)
- [茶服](https://teatube.cn/tos/)
- [TOP](http://tetrisonline.pl/)

## 🚀 安装

- 使用 nb-cli

```bash
nb plugin install nonebot-plugin-tetris-stats
```

- 使用 poetry

```bash
poetry add nonebot-plugin-tetris-stats
```

- 使用 pip ~~不推荐~~

```bash
pip install nonebot-plugin-tetris-stats
```

## ♿️ 使用

- 参考 NoneBot2 文档 [加载插件](https://nonebot.dev/docs/tutorial/create-plugin#%E5%8A%A0%E8%BD%BD%E6%8F%92%E4%BB%B6)

## 🎉 鸣谢

- [NoneBot2](https://v2.nonebot.dev/)
- 所有为机器人生态做出贡献的人❤️

## 📝 开源

本项目使用 [AGPL-3.0](https://github.com/shoucandanghehe/nonebot-plugin-tetris-stats/blob/main/LICENSE) 许可证开源

## 🤓☝ 给个 star 吧

<a href="https://star-history.com/#A-Minos/nonebot-plugin-tetris-stats&Date">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=A-Minos/nonebot-plugin-tetris-stats&type=Date&theme=dark" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=A-Minos/nonebot-plugin-tetris-stats&type=Date" />
   <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=A-Minos/nonebot-plugin-tetris-stats&type=Date" />
 </picture>
</a>

### TETR.IO 玩家分组

- `iogroup list` 列出本实例的分组；`iogroup show "中国国家队"` 查看分组的 TR 榜。每页 25 人，可用 `--page 2` 翻页。榜单使用最新联赛快照，并标出有排名记录的人数与成员总数；未进入快照的成员列在有排名的成员后面，以 UID 显示。
- `iogroup create "中国国家队"` / `iogroup delete "中国国家队"` 创建或删除分组。
- `iogroup add "中国国家队" <用户名或UID>` / `iogroup remove "中国国家队" <用户名或UID>` 管理成员。按 UID 保存，改名不影响成员关系。
- 分组由同一机器人实例的会话共享。组名区分大小写，包含空格时加双引号。管理命令默认关闭，可分别授权 `tetris.TETRIO.group.create`、`tetris.TETRIO.group.delete`、`tetris.TETRIO.group.add`、`tetris.TETRIO.group.remove`。
