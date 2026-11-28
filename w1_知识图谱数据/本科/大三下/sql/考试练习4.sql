#嵌套查询/子查询：先执行子查询再执行父查询
# 1.计算3月（Month）出发的航班平均距离（Distance）是多少？
select avg(Distance) from flight_info where Id in
(select Id from flight_date where `Month`=3) ;

# 2.统计从LAS出发（Origin）、并且计划出发时间（CRSDepTime）在9点~11点的航班有多少个？
select count(*) from flight_time where (CRSDepTime between 900 and 1100) and
Id in 
(select Id from flight_info where Origin='LAX');

# 3.查询从LAS出发、计划出发时间在9点~11点的航班都是在哪些月份？
select `Month` from flight_date where 
Id in (select Id from flight_time where (CRSDepTime between 900 and 1100))
and
Id in (select Id from flight_info where Origin='LAS');

select `Month` from flight_date where 
Id in 
  (select Id from flight_time where (CRSDepTime between 900 and 1100) and 
     Id in (select Id from flight_info where Origin='LAS'));

# 这些航班的平均距离是多少？
select avg(Distance) from flight_info where Id in
(select Id from flight_date where `Month` in (4,9,10,10)) ;

#结合
select avg(Distance) from flight_info where Id in
(select Id from flight_date where `Month` in (
select `Month` from flight_date where 
Id in 
  (select Id from flight_time where (CRSDepTime between 900 and 1100) and 
     Id in (select Id from flight_info where Origin='LAS'))
     )) ;

# 4.计算从LAS出发，到达（DepTime、CRSDepTime）延误时间超过20的航班的平均距离？
select avg(Distance) from flight_info where Origin='LAS' and Id in 
(select Id from flight_time where DepTime-CRSDepTime>20);

# 5.计算从LAS出发，经过一站中转，然后到达LAX的航班组合有多少？不重复的航班组合有多少？
select count(distinct(Dest)) from flight_info where Origin='LAS' and Dest in 
(select Origin from flight_info where Dest='LAX');

#any表示任意一个;all表示全部，和any用法相同
#查询从MDW机场出发，并且航线距离大于“参考航线”中任意一个航线的，其中“参考航线”为MDW机场出发并且距离大于1500的航线。
select * from flight_info where Origin='MDW' and 
Distance > any(select Distance from flight_info where Origin='MDW' and Distance>1500);

#子查询/嵌套查询综合练习
# 1.对航线距离（Distance）小于平均水平的航班，平均出发延误（DepTime, CRSDepTime）时间为多少？对大于平均水平的航班，延误时间是多少？
select avg(DepTime-CRSDepTime) from flight_time where Id in
(select Id from flight_info 
where Distance >= (select avg(Distance) from flight_info));


# 2.查询：在4月的周末出发，并且出发机场的累计航班记录大于100条，满足这样要求的目的地机场有哪些？
select Dest from flight_info where 
Origin in 
(select Origin from flight_info group by Origin having count(*)>100)
and Id in
(select Id from flight_date where `Month`=4 and `Weekday` in (6,7));


# 3.查询：小明整理了一份航班列表，这些航班都是从带有L字母的机场出发、到达带有S字母的机场；
# 请参考这份列表，查询航线距离比列表中任何一个都更大的航班，计算相应的平均到达延误时间。
select avg(ArrTime-CRSArrTime) from flight_time where Id
in
(select Id from flight_info where
Distance >
all(select Distance from flight_info where Origin like '%L%' and Dest like '%S%'));
