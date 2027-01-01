select pr_id from {{ ref('pr_features') }}
where repo_merged_share not between 0 and 1 or repo_merged_share_30d not between 0 and 1
   or author_merged_share not between 0 and 1 or author_repo_merged_share not between 0 and 1
   or agent_repo_merged_share not between 0 and 1
   or repo_opened < 0 or repo_still_open < 0 or repo_opened_30d < 0 or repo_opened_30d > repo_opened
   or agent_repo_opened > repo_opened or author_repo_opened > author_opened
