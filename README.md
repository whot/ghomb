# GitHub Offline Markdown Backup

`ghomb` is a CLI that pulls down issue/merge request data from github and
converts it via jinja2 templates to another format, e.g. markdown.

## Usage

You should prefix commands with `uv run` if running from the repository.

```
$ export GHOMB_GITLAB_TOKEN="token-value"
$ ghomb cache-issues whot/ghomb
# tree $XDG_CACHE_HOME/whot/ghomb shows the cached files
$ ghomb convert-issues whot/ghomb
$ tree $PWD/whot/ghomb show the converted files
```
See the `--help` output for each command for further features.

## License

GPLv3
