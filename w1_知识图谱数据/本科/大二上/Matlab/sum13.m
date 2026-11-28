function y=sum13(n)
if rem(n,1)~=0
    disp('请输入整数')
end
if rem(n,1)==0
    a=2^n;
    b=num2str(a);
    c=str2num(b');
    y=sum(c);
end
end