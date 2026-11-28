#第一题
for (i in 100:200){
  if (i %% 4 == 2 && i %% 7 == 3 && i %% 9 == 5){
    print(i)
  }
}
#第二题
F <- function(num) {
  num_str <- as.character(num)
  n <- nchar(num_str)
  sum <- sum(as.numeric(strsplit(num_str, "")[[1]]) ^ n)
  return(num == sum)
}
A <- c()
for (i in 100:999){
  if (F(i)){
    A <- c(A, i)
  }
}
print(A)
#第三题
F3 <- function(matrix){
  x <- sum(matrix == 0)
  return(x)
}
m <- 3
n <- 4
A <- matrix(c(1, 0, 0, 0, 5, 7, 3, 8, 9, 15, 0, 12), nrow = m, ncol = n)
x <- F3(A)
print(x)
#第四题
F4 <- function(){
  for (i in 1000:9999){
    a <- as.numeric(substr(i, 1, 1))
    b <- as.numeric(substr(i, 2, 2))
    c <- as.numeric(substr(i, 3, 3))
    if (i == (5*c + 1)^2){
      return(i)
    }
  }
}
result <- F4()
print(result)
#第五题
pi <- 0
n <- 1
error <- 1
while (error >= 1e-6){
  a <- (-1)^(n+1) * (1 / (2*n - 1))
  pi <- pi + a
  n <- n + 1
  error <- abs(pi * 4 - pi)
}
print(pi * 4)
# 初始化变量
pi_estimate <- 0
n <- 1
error <- 1

# 计算π的近似值直到误差小于10^-6
while (error >= 1e-6){
  term <- (-1)^(n+1) * (1 / (2*n - 1))
  pi_estimate <- pi_estimate + term
  n <- n + 1
  error <- abs(pi_estimate * 4 - pi)
}

# 输出结果
print(pi_estimate * 4)