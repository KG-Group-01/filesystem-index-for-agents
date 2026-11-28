movie=read.csv("C:\\Users\\oreo\\Documents\\大三上\\r语言\\电影数据.csv")
movie$showtime=as.Date(movie$showtime)
head(movie$showtime)
class(movie$showtime)
head(shrt(movie$showtime))

format

c(1,1,1,1,1)
c("a","b","c")
set.seed(1234)##设置种子，使得下一步的随机数结果固定
sample(1:10,5)
x=c(1,1,1,3,3,3)
x[5]##引用x第五个元素
which(x==3)##x=3的元素位置
x==3
which.max(x)
witch.min(x)
x==max(x)
which(x==max(x))

intersect
union
setdiff

nchar(movie$name)
length("hello world")
hist

substr("欢迎来到R语言的课堂",2,4)

x=c(1,2,3,4)
length(x)
max(x)
min(x)
range(x)

##sort和order
set.seed(1234)
(x=sample(8,5))
sort(x,decreasing=T)##排序
order(x)##排序后输出每个元素位置
x[order(x)]##和sort相同

##rank和order
test=c(2,4,3,1)
order(test)
rank(test)##第几名

##match和cut
num=c(1,1,1,2,3,3,1,2,3,3,2,3,4,1,2,3,4)
(x=letters[num])
y=c("b","d","a","c")
match(x,y)##x在y中的位置
(age=sample(21:100,20,replace=T))
label=c("壮年","中年","长辈","老年")
ages=cut(age,breaks=c(20,30,50,70,100),labels=label)
