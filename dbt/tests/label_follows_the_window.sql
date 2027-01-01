-- A label exists only when the full window ends before the cutoff.
select pr_id from {{ ref('pr_features') }}
where (is_not_merged is not null) <> label_is_known
   or (label_is_known and {{ label_deadline('opened_at') }} > cast('{{ var("dataset_cutoff") }}' as timestamp))
