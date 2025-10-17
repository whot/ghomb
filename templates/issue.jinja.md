# {{issue.title}} (#{{issue.number}})

- Opened: {{issue.created_at[:10]}}
{% if issue.closed_at %}
- Closed: {{issue.closed_at[:10]}}
{% endif %}
{% if issue.user %}
- Author: {{issue.user.login}}
{% endif %}
- URL: {{issue.html_url}}
{% if issue.labels %}
- Labels: {% for label in issue.labels %}{{label.name}}{% if not loop.last %}, {% endif %}{% endfor %}
{% endif %}
{% if issue.is_pull_request %}
- Type: Pull Request
{% else %}
- Type: Issue
{% endif %}

## Description

{{issue.body or "(No description provided)"}}


## Comments

{% if notes %}
{% for note in notes %}

---

**On {{note.created_at[:10]}} {{note.user.login if note.user else "unknown"}} wrote:**

{{note.body}}

{% endfor %}
{% else %}
No comments.
{% endif %}
