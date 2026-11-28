function s= jiaogu(n)
while n<=0
    error('n不能小于等于0')
end
while n==1
    disp(n)
    break  %一定需要使用break
end
while n>1
    if mod(n,2)==0
        n=n/2
    else
        n=3*n+1
    end
end
end

