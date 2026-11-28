###定型数据描述
##频数frequency
#频率-频数/总数
library(ISLR)
table(Carseats$shelveLoc)
n=dim(Carseats)[1]#第一维度有多少行
n=length(Carseats$shelveLoc)
table(Carseats$shelveLoc)/n

?Default
table(Default$default,Default$student)
table(Default$default)
