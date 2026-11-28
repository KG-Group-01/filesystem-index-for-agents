#1.
set.seed(300)
t=1:100
e=rnorm(100, mean = 0, sd = 10)
y=100*sin(t/5) + 5*t + e
plot(t, y, type = "l",xlab = "Time", ylab = "Value", main = "Time Series Plot")
poly_reg=function(degree, x, y) {
  M=lm(y ~ poly(x, degree, raw = TRUE))
  return(M)
}
MSE=function(M, x, y) {
  y_pred=predict(M, newdata = data.frame(x = x))
  mse=mean((y - y_pred)^2)
  return(mse)
}
k=5
folds=cut(seq(1, length(t)), breaks = k, labels = FALSE)
mse_values=numeric(10)
for (degree in 1:10) {
  mse=0
  for (i in 1:k) {
    validation=which(folds == i)
    training=which(folds != i)
    M=poly_reg(degree, t[training], y[training])
    mse=mse + MSE(M, t[validation], y[validation])
  }
  mse_values[degree]=mse/k
}
print(mse_values)

rm(list=ls())


#2.(1)
set.seed(300)
n_datasets=100
n_samples=200
beta0=1
beta1=3
beta2=5
beta2_estimates=numeric(n_datasets)
for (i in 1:n_datasets) {
  X1=rnorm(n_samples, mean = 0, sd = 1)
  X2=rnorm(n_samples, mean = 0, sd = 1)
  e=rnorm(n_samples, mean = 0, sd = 1)
  y=beta0 + beta1*X1 + beta2*X2 + e
    model=lm(y ~ X1 + X2)
  beta2_estimate=coef(model)[3]
  beta2_estimates[i]=beta2_estimate
}
hist(beta2_estimates,xlab = "Beta2 Estimate")
mean(beta2_estimates)
var(beta2_estimates)

#(2)
bootstrap_samples=200
bootstrap_beta2_estimates=numeric(bootstrap_samples)

for (i in 1:bootstrap_samples) {
  bootstrap_indices=sample(1:n_samples, replace = TRUE)
  bootstrap_y=y[bootstrap_indices]
  bootstrap_X1=X1[bootstrap_indices]
  bootstrap_X2=X2[bootstrap_indices]
  bootstrap_model=lm(bootstrap_y ~ bootstrap_X1 + bootstrap_X2)
  bootstrap_beta2_estimate=coef(bootstrap_model)[3]
  bootstrap_beta2_estimates[i]=bootstrap_beta2_estimate
}
hist(bootstrap_beta2_estimates,xlab = "Bootstrap Beta2 Estimate")
mean(bootstrap_beta2_estimates)
var(bootstrap_beta2_estimates)

#(3)
boxplot(beta2_estimates, bootstrap_beta2_estimates, names = c("OLS", "Bootstrap"))