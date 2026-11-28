use test;
select count(distinct(Dest)) from flight_info;

select avg(ArrTime-CRSArrTime) from flight_time where (DepTime between 1600 and 1800) and Id in
(select Id from flight_info where Origin like 'L%');

select avg(ArrTime-CRSArrTime) from flight_time where (DepTime between 800 and 1100) and Id in
(select Id from flight_info where Dest in ('LAX','LAS'));

select Origin,avg(Distance) from flight_info 
group by Origin
order by avg(Distance) desc limit 3;

select count(Dest) from flight_info where Origin='MDW' and Dest in 
(select Origin from flight_info where Dest='LAS');

CREATE TABLE flight_small AS SELECT * FROM flight_info where Origin='LAS';
select avg(DepTime-CRSDepTime) from flight_time as ft left outer join flight_small as fis on ft.Id=fis.Id
where ft.DepTime between 600 and 1100;


select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time;

select avg(DepTime-CRSDepTime), `时间段` from
(select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time) as new_table left outer join flight_info as fi
on fi.Id = new_table.Id where fi.Origin='MDW' group by `时间段`;

select avg(ArrTime-CRSArrTime), `时间段`
from
(select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time) as new_table group by `时间段`
