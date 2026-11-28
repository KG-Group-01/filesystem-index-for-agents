#表连接最基础，交叉连接赘余，内连接是取并集补上null

#内连接inner join
# 1.计算3月（Month）出发的航班平均距离（Distance）是多少？
# 嵌套查询
select avg(Distance) from flight_info where Id in 
(select Id from flight_date where Month = 3);
# inner join
select avg(Distance) from flight_info as fi inner join flight_date as fd 
on fi.Id = fd.Id where `Month`=3;

# 2.统计从LAS出发（Origin）、并且计划出发时间（CRSDepTime）在9点~11点的航班有多少个？
# 嵌套查询
select count(*) from flight_time where CRSDepTime between 900 and 1100 
and Id in (select Id from flight_info where Origin = 'LAS');
#inner join
select count(*) from
flight_info as fi inner join flight_time as ft
on fi.Id = ft.Id
where Origin='LAS' and CRSDepTime between 900 and 1100;

# 3.查询从LAS出发、计划出发时间在9点~11点的航班都是在哪些月份？这些航班的平均距离是多少？
# 嵌套查询 
select `Month` from flight_date where Id in
(select Id from flight_time where CRSDepTime between 900 and 1100 
and Id in (select Id from flight_info where Origin = 'LAS'));
#inner join
select avg(Distance) from flight_time ft inner join flight_date fd inner join flight_info fi
on ft.Id = fd.Id and fd.Id = fi.Id
where CRSDepTime between 900 and 1100 
and   Origin = 'LAS'
and  `Month` in (4,9,10);

# 4.计算从LAS出发，到达（DepTime、CRSDepTime）延误时间超过20的航班的平均距离？
# 嵌套查询  
select avg(Distance) from flight_info where Origin='LAS' and Id in
(select Id from flight_time where DepTime-CRSDepTime>20);
#inner join
select avg(Distance) from
flight_info as fi inner join flight_time as ft
on fi.Id = ft.Id
where DepTime-CRSDepTime>20
and Origin='LAS';

# 5.计算从LAS出发，经过一站中转，然后到达LAX的航班组合有多少？和嵌套查询的结果是否有差别？
#嵌套查询
select count(distinct(Origin)) from flight_info where Dest='LAX' and Origin in
(select Dest from flight_info where Origin='LAS');
# 10 - 去重
# 28
#inner join
select count(distinct(f1.Dest)) from
flight_info as f1 inner join flight_info as f2
on f1.Dest = f2.Origin
where f2.Dest='LAX' and f1.Origin='LAS';
# 10 - 去重
# 83

#外连接
show tables;
CREATE TABLE flight_info_small AS SELECT * FROM flight_info limit 500

# avg(DepTime-CRSDepTime)
select avg(DepTime-CRSDepTime) from flight_time as ft left outer join flight_info_small as fis
on ft.Id = fis.Id where DepTime between 1900 and 2200 and Distance > 500
# 0.2327 -4.3050
# 26.4805 35.5714  - where 时间
# 44 - 44

# 2.将 flight_time 和 filight_info_small 表进行右连接，然后和 flight_date 表进行左连接，然后查询平均到达延误（ArrTime、CRSArrTime）？
#出发机场为 LAX、并且出发的月份是3月、并且出发时间在9点之后
select * from
flight_time as ft right outer join flight_info_small as fis on ft.Id=fis.Id
left outer join flight_date as fd on fis.Id=fd.Id where fis.Origin='LAX' and fd.Month=3
and ft.DepTime>900


#case when...then、end as
#1.将时间划分为4个时间段（0~8 早上、8~12 上午、12~16 下午、16~24晚上），展示前10行结果；
select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time limit 10;

# 2.统计各个时间段中的平均到达延误时间（ArrTime、CRSArrTime）
select avg(ArrTime-CRSArrTime), `时间段`
from
(select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time) as new_table group by `时间段`

# 3.统计各个时间段中航班的平均航线距离（Distance）
select avg(Distance), `时间段` from
(select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time) as new_table left outer join flight_info as fi
on fi.Id = new_table.Id group by `时间段`

# 4.统计3月份“下午”时段出发的航班的平均到达延误
select avg(ArrTime-CRSArrTime), `时间段` from
(select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time) as new_table left outer join flight_date as fd
on fd.Id = new_table.Id where `Month`=3 and `时间段`='下午'

select avg(ArrTime-CRSArrTime),
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段` from flight_time as ft left join flight_date as fd
on ft.Id = fd.Id where `Month`=3 and `时间段`='下午'


# 5.“晚上”出发的航班数量是“上午”出发的航班数量的多少倍？
select 
sum(case when DepTime between 1800 and 2400 then 1 else 0 end)
/
sum(case when DepTime between 800 and 1200 then 1 else 0 end) as ABC
from flight_time
